from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from vobe.db.models import Builder, BuilderMemory, BuilderRepo
from vobe.ingest.pipeline import IngestedSignals
from vobe.llm.client import LLMClient, get_llm_client

DNA_SYSTEM_PROMPT = (
    "You are VOBE's proof-of-work profiling engine. Analyze the builder's actual "
    "GitHub repositories, commit cadence, languages, README quality, and public social "
    "metadata. Never invent metrics or repositories not present in CONTEXT_JSON. "
    "Classify the builder into one archetype: Cracked Infra Engineer, "
    "Design-Obsessed Frontend, AI Systems Builder, Full-Stack Product Shipper, "
    "DevTools Craftsman, or Growth & Distribution Hustler. Write concise, technical copy "
    "without hype, emojis, or em dashes."
)


class BuilderDNA(BaseModel):
    archetype: str
    execution_score: float = Field(ge=0.0, le=100.0)
    shipping_cadence: str
    primary_stack: List[str] = Field(default_factory=list)
    domain_obsessions: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    blind_spots: List[str] = Field(default_factory=list)
    ideal_complement_archetypes: List[str] = Field(default_factory=list)
    ideal_complement_summary: str
    summary: str


class DealbreakerInput(BaseModel):
    location: Optional[str] = None
    timezone_offset: int = 0
    max_tz_diff_hours: int = 6
    remote_ok: bool = True
    commitment_level: str = "full_time"
    role_seeking: str = "any"
    equity_expectation: str = "equal_split"


def build_dna_text(
    dna: BuilderDNA,
    signals: Optional[IngestedSignals] = None,
    repos: Optional[List[Dict[str, Any]]] = None,
) -> str:
    repo_bits: List[str] = []
    if signals and signals.repos:
        for r in signals.repos[:5]:
            repo_bits.append(f"{r.name} ({r.language}): {r.description}")
    elif repos:
        for r in repos[:5]:
            repo_bits.append(
                f"{r.get('name', '')} ({r.get('language', '')}): {r.get('description', '')}"
            )
    parts = [
        f"Archetype: {dna.archetype}",
        f"Stack: {', '.join(dna.primary_stack)}",
        f"Obsessions: {', '.join(dna.domain_obsessions)}",
        f"Summary: {dna.summary}",
        f"Repos: {'; '.join(repo_bits)}",
    ]
    return "\n".join(parts)


def build_complement_text(
    dna: BuilderDNA,
    memories: Optional[List[Dict[str, Any]]] = None,
    role_seeking: str = "any",
) -> str:
    mem_lines: List[str] = []
    for m in memories or []:
        cat = m.get("category", "preference")
        if cat in ("preference", "project_idea"):
            tags = ", ".join(m.get("tags") or [])
            mem_lines.append(f"[{cat}] {m.get('content', '')} ({tags})")

    parts = [
        f"Seeking complementary archetypes: {', '.join(dna.ideal_complement_archetypes)}",
        f"Role seeking: {role_seeking}",
        f"Complement profile: {dna.ideal_complement_summary}",
        f"Covers blind spots: {', '.join(dna.blind_spots)}",
    ]
    if mem_lines:
        parts.append("Screening preferences: " + " | ".join(mem_lines))
    return "\n".join(parts)


class BuilderProfiler:
    def __init__(self, llm: Optional[LLMClient] = None) -> None:
        self.llm = llm or get_llm_client()

    async def profile(
        self,
        signals: IngestedSignals,
        memories: Optional[List[Dict[str, Any]]] = None,
        role_seeking: str = "any",
    ) -> Tuple[BuilderDNA, List[float], List[float]]:
        context = {
            "github_username": signals.github_username,
            "bio": signals.bio,
            "location": signals.location,
            "primary_stack": signals.primary_stack,
            "metrics": signals.metrics,
            "repos": [
                {
                    "name": r.name,
                    "language": r.language,
                    "stars": r.stars,
                    "forks": r.forks,
                    "commits_90d": r.commits_90d,
                    "readme_score": r.readme_score,
                    "description": r.description,
                }
                for r in signals.repos[:8]
            ],
            "social": signals.social,
        }
        prompt = (
            "Generate an objective BuilderDNA profile from these real engineering signals.\n"
            f"CONTEXT_JSON:\n{json.dumps(context, default=str)}"
        )
        dna = await self.llm.generate_structured(
            prompt=prompt,
            system_prompt=DNA_SYSTEM_PROMPT,
            response_model=BuilderDNA,
        )
        dna_vec = await self.llm.embed(build_dna_text(dna, signals=signals))
        comp_vec = await self.llm.embed(
            build_complement_text(dna, memories=memories, role_seeking=role_seeking)
        )
        return dna, dna_vec, comp_vec


async def refresh_complement_embedding(
    session: AsyncSession,
    builder: Builder,
    llm: Optional[LLMClient] = None,
) -> List[float]:
    client = llm or get_llm_client()
    mem_rows = (
        await session.execute(
            select(BuilderMemory).where(
                BuilderMemory.builder_id == builder.id,
                BuilderMemory.active.is_(True),
            )
        )
    ).scalars().all()

    memories = [
        {"category": m.category, "content": m.content, "tags": m.tags}
        for m in mem_rows
    ]
    dna = BuilderDNA.model_validate(builder.builder_dna)
    comp_text = build_complement_text(
        dna,
        memories=memories,
        role_seeking=builder.role_seeking,
    )
    comp_vec = await client.embed(comp_text)
    builder.complement_embedding = comp_vec
    await session.flush()
    return comp_vec


async def upsert_ingested_builder(
    session: AsyncSession,
    signals: IngestedSignals,
    dealbreakers: DealbreakerInput,
    llm: Optional[LLMClient] = None,
) -> Builder:
    existing = (
        await session.execute(
            select(Builder)
            .options(selectinload(Builder.memories))
            .where(Builder.github_username == signals.github_username)
        )
    ).scalar_one_or_none()

    existing_memories: List[Dict[str, Any]] = []
    if existing:
        existing_memories = [
            {"category": m.category, "content": m.content, "tags": m.tags}
            for m in existing.memories
            if m.active
        ]

    profiler = BuilderProfiler(llm=llm)
    dna, dna_vec, comp_vec = await profiler.profile(
        signals,
        memories=existing_memories,
        role_seeking=dealbreakers.role_seeking,
    )

    resolved_location = (dealbreakers.location or signals.location or "Remote").strip()
    peak_hours = str(signals.metrics.get("peak_coding_hours", "Irregular / Private Commits"))
    raw_signals_dict = {
        "metrics": signals.metrics,
        "social": signals.social,
    }

    if existing is None:
        builder = Builder(
            github_username=signals.github_username,
            display_name=signals.display_name or signals.github_username,
            avatar_url=signals.avatar_url,
            bio=signals.bio,
            location=resolved_location,
            timezone_offset=dealbreakers.timezone_offset,
            max_tz_diff_hours=dealbreakers.max_tz_diff_hours,
            remote_ok=dealbreakers.remote_ok,
            commitment_level=dealbreakers.commitment_level,
            role_seeking=dealbreakers.role_seeking,
            equity_expectation=dealbreakers.equity_expectation,
            x_handle=signals.x_handle,
            portfolio_url=signals.portfolio_url,
            indiehackers_url=signals.indiehackers_url,
            producthunt_url=signals.producthunt_url,
            archetype=dna.archetype,
            execution_score=dna.execution_score,
            peak_coding_hours=peak_hours,
            primary_stack=dna.primary_stack,
            domain_obsessions=dna.domain_obsessions,
            raw_signals=raw_signals_dict,
            builder_dna=dna.model_dump(),
            dna_embedding=dna_vec,
            complement_embedding=comp_vec,
        )
        session.add(builder)
        await session.flush()
    else:
        builder = existing
        builder.display_name = signals.display_name or signals.github_username
        builder.avatar_url = signals.avatar_url
        builder.bio = signals.bio
        builder.location = resolved_location
        builder.timezone_offset = dealbreakers.timezone_offset
        builder.max_tz_diff_hours = dealbreakers.max_tz_diff_hours
        builder.remote_ok = dealbreakers.remote_ok
        builder.commitment_level = dealbreakers.commitment_level
        builder.role_seeking = dealbreakers.role_seeking
        builder.equity_expectation = dealbreakers.equity_expectation
        builder.x_handle = signals.x_handle
        builder.portfolio_url = signals.portfolio_url
        builder.indiehackers_url = signals.indiehackers_url
        builder.producthunt_url = signals.producthunt_url
        builder.archetype = dna.archetype
        builder.execution_score = dna.execution_score
        builder.peak_coding_hours = peak_hours
        builder.primary_stack = dna.primary_stack
        builder.domain_obsessions = dna.domain_obsessions
        builder.raw_signals = raw_signals_dict
        builder.builder_dna = dna.model_dump()
        builder.dna_embedding = dna_vec
        builder.complement_embedding = comp_vec

        await session.execute(
            delete(BuilderRepo).where(BuilderRepo.builder_id == builder.id)
        )
        await session.flush()

    for repo in signals.repos:
        session.add(
            BuilderRepo(
                builder_id=builder.id,
                name=repo.name,
                full_name=repo.full_name,
                description=repo.description,
                language=repo.language,
                stars=repo.stars,
                forks=repo.forks,
                is_fork=repo.is_fork,
                commits_90d=repo.commits_90d,
                readme_score=repo.readme_score,
                readme_excerpt=repo.readme_excerpt,
                html_url=repo.html_url,
                pushed_at=repo.pushed_at,
            )
        )

    await session.commit()

    refreshed = (
        await session.execute(
            select(Builder)
            .options(selectinload(Builder.repos), selectinload(Builder.memories))
            .where(Builder.id == builder.id)
        )
    ).scalar_one()
    return refreshed
