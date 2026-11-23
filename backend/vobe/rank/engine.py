from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from vobe.db.models import Builder, MatchRecord
from vobe.llm.client import LLMClient, get_llm_client

MATCH_SYSTEM_PROMPT = (
    "You are VOBE's match explanation engine. Explain why two builders complement "
    "each other across two required sections: why_you_fit and why_they_might_join. "
    "Every EvidenceBullet MUST cite concrete evidence_refs strictly taken from the "
    "repository names, languages, or metric keys provided in CONTEXT_JSON. "
    "Never invent repository names, metrics, or facts. Keep copy concise and technical, "
    "with zero emojis and zero em dashes."
)

ALLOWED_METRIC_REFS = {
    "commit_cadence",
    "peak_coding_hours",
    "shipped_ratio",
    "execution_score",
    "readme_score",
    "commits_90d",
}

_SYMMETRIC_SYNERGY_PAIRS: Dict[frozenset, float] = {
    frozenset(("Cracked Infra Engineer", "Design-Obsessed Frontend")): 1.00,
    frozenset(("Cracked Infra Engineer", "Growth & Distribution Hustler")): 0.95,
    frozenset(("Cracked Infra Engineer", "Full-Stack Product Shipper")): 0.85,
    frozenset(("Cracked Infra Engineer", "AI Systems Builder")): 0.65,
    frozenset(("Cracked Infra Engineer", "DevTools Craftsman")): 0.45,
    frozenset(("AI Systems Builder", "Design-Obsessed Frontend")): 1.00,
    frozenset(("AI Systems Builder", "Growth & Distribution Hustler")): 0.95,
    frozenset(("AI Systems Builder", "Full-Stack Product Shipper")): 0.85,
    frozenset(("AI Systems Builder", "DevTools Craftsman")): 0.70,
    frozenset(("DevTools Craftsman", "Growth & Distribution Hustler")): 0.95,
    frozenset(("DevTools Craftsman", "Design-Obsessed Frontend")): 0.80,
    frozenset(("DevTools Craftsman", "Full-Stack Product Shipper")): 0.75,
    frozenset(("Design-Obsessed Frontend", "Growth & Distribution Hustler")): 0.75,
    frozenset(("Design-Obsessed Frontend", "Full-Stack Product Shipper")): 0.65,
    frozenset(("Growth & Distribution Hustler", "Full-Stack Product Shipper")): 0.90,
}


def get_archetype_synergy(source_archetype: str, target_archetype: str) -> float:
    if source_archetype == target_archetype:
        return 0.15
    return _SYMMETRIC_SYNERGY_PAIRS.get(
        frozenset((source_archetype, target_archetype)),
        0.50,
    )


class ScoreBreakdown(BaseModel):
    forward_fit: float
    reverse_fit: float
    archetype_synergy: float
    execution_trust: float
    memory_alignment: float


class EvidenceBullet(BaseModel):
    claim: str
    evidence_refs: List[str] = Field(default_factory=list)


class MatchExplanation(BaseModel):
    why_you_fit: List[EvidenceBullet] = Field(default_factory=list)
    why_they_might_join: List[EvidenceBullet] = Field(default_factory=list)
    summary: str


class RankedCandidate(BaseModel):
    target_builder_id: UUID
    github_username: str
    display_name: str
    avatar_url: str
    location: str
    timezone_offset: int
    commitment_level: str
    equity_expectation: str
    archetype: str
    execution_score: float
    peak_coding_hours: str
    primary_stack: List[str]
    domain_obsessions: List[str]
    total_score: float
    complementarity_score: float
    score_breakdown: Dict[str, float] = Field(default_factory=dict)
    why_you_fit: List[EvidenceBullet]
    why_they_might_join: List[EvidenceBullet]
    cited_repos: List[str]
    grounding_verified: bool
    summary: str
    top_repos: List[Dict[str, Any]] = Field(default_factory=list)


def cosine_similarity(vec_a: Optional[Iterable[float]], vec_b: Optional[Iterable[float]]) -> float:
    if vec_a is None or vec_b is None:
        return 0.0
    a = list(vec_a)
    b = list(vec_b)
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def passes_dealbreakers(
    source: Dict[str, Any],
    target: Dict[str, Any],
    red_line_tags: Optional[List[str]] = None,
) -> bool:
    if str(source.get("id")) == str(target.get("id")):
        return False

    src_commit = str(source.get("commitment_level", "full_time"))
    tgt_commit = str(target.get("commitment_level", "full_time"))
    if src_commit != "any" and tgt_commit != src_commit:
        return False

    src_eq = str(source.get("equity_expectation", "flexible"))
    tgt_eq = str(target.get("equity_expectation", "flexible"))
    if src_eq != "flexible" and tgt_eq != "flexible" and src_eq != tgt_eq:
        return False

    max_tz = int(source.get("max_tz_diff_hours", 6))
    src_remote = bool(source.get("remote_ok", True))
    tgt_remote = bool(target.get("remote_ok", True))
    tz_diff = abs(int(source.get("timezone_offset", 0)) - int(target.get("timezone_offset", 0)))
    if (not (src_remote and tgt_remote) or max_tz < 12) and tz_diff > max_tz:
        return False

    if red_line_tags:
        target_blob = " ".join(
            [
                str(target.get("archetype", "")),
                str(target.get("bio", "")),
                " ".join(target.get("primary_stack") or []),
                " ".join(target.get("domain_obsessions") or []),
                " ".join(
                    f"{r.get('name', '')} {r.get('description', '')} {r.get('language', '')}"
                    for r in (target.get("repos") or [])
                ),
            ]
        ).lower()
        for tag in red_line_tags:
            clean_tag = tag.strip().lower()
            if clean_tag and re.search(rf"\b{re.escape(clean_tag)}\b", target_blob):
                return False

    return True


def compute_bidirectional_score(
    source_dna_vec: Optional[Iterable[float]],
    source_comp_vec: Optional[Iterable[float]],
    target_dna_vec: Optional[Iterable[float]],
    target_comp_vec: Optional[Iterable[float]],
    source_dna: Dict[str, Any],
    source_archetype: str,
    target_archetype: str,
    target_execution_score: float,
    target_profile_blob: str,
    positive_memories: Optional[List[Dict[str, Any]]] = None,
    target_shipped_ratio: float = 1.0,
) -> Tuple[float, float, Dict[str, float]]:
    forward_fit = max(0.0, cosine_similarity(source_comp_vec, target_dna_vec))
    reverse_fit = max(0.0, cosine_similarity(target_comp_vec, source_dna_vec))

    archetype_synergy = get_archetype_synergy(source_archetype, target_archetype)
    ideal_complements = set(source_dna.get("ideal_complement_archetypes") or [])
    if target_archetype in ideal_complements:
        archetype_synergy = min(1.0, max(archetype_synergy, 0.90))

    exec_norm = max(0.0, min(100.0, target_execution_score)) / 100.0
    shipped_factor = 0.70 + 0.30 * min(1.0, max(0.0, target_shipped_ratio))
    execution_trust = max(0.0, min(1.0, exec_norm * shipped_factor))

    memory_alignment = 0.0
    if positive_memories:
        lowered_blob = target_profile_blob.lower()
        hits = 0
        total_terms = 0
        for mem in positive_memories:
            tags = [str(t).lower().strip() for t in (mem.get("tags") or []) if str(t).strip()]
            content_tokens = [
                w
                for w in re.findall(r"[a-z0-9+#.-]{3,}", str(mem.get("content", "")).lower())
                if w not in {"with", "that", "this", "want", "need", "looking", "build", "building"}
            ]
            terms = set(tags + content_tokens[:6])
            total_terms += len(terms)
            for term in terms:
                if term in lowered_blob:
                    hits += 1
        if total_terms > 0:
            memory_alignment = min(1.0, hits / max(1, min(total_terms, 6)))

        raw_total = (
            0.24 * forward_fit
            + 0.16 * reverse_fit
            + 0.24 * archetype_synergy
            + 0.14 * execution_trust
            + 0.22 * memory_alignment
        )
    else:
        raw_total = (
            0.30 * forward_fit
            + 0.20 * reverse_fit
            + 0.30 * archetype_synergy
            + 0.20 * execution_trust
        )

    complementarity = 0.45 * forward_fit + 0.30 * reverse_fit + 0.25 * archetype_synergy
    breakdown = {
        "forward_fit": round(forward_fit, 4),
        "reverse_fit": round(reverse_fit, 4),
        "archetype_synergy": round(archetype_synergy, 4),
        "execution_trust": round(execution_trust, 4),
        "memory_alignment": round(memory_alignment, 4),
    }
    total_score = round(max(0.0, min(0.99, raw_total)), 4)
    return total_score, round(max(0.0, min(0.99, complementarity)), 4), breakdown


def verify_grounding(
    explanation: MatchExplanation,
    source_repos: List[Dict[str, Any]],
    target_repos: List[Dict[str, Any]],
    source_meta: Dict[str, Any],
    target_meta: Dict[str, Any],
) -> Tuple[bool, List[str], List[str]]:
    """Verify every cited evidence_ref against real ingested repositories and metrics."""
    allowed_refs: Set[str] = set(ALLOWED_METRIC_REFS)
    allowed_repos_lower: Set[str] = set()

    for repo in [*source_repos, *target_repos]:
        name = str(repo.get("name") or "").strip()
        full_name = str(repo.get("full_name") or "").strip()
        lang = str(repo.get("language") or "").strip()
        if name:
            allowed_refs.add(name.lower())
            allowed_repos_lower.add(name.lower())
        if full_name:
            allowed_refs.add(full_name.lower())
            allowed_repos_lower.add(full_name.lower())
        if lang and lang.lower() != "unknown":
            allowed_refs.add(lang.lower())

    for meta in (source_meta, target_meta):
        uname = str(meta.get("github_username") or "").strip()
        arch = str(meta.get("archetype") or "").strip()
        peak = str(meta.get("peak_coding_hours") or "").strip()
        if uname:
            allowed_refs.add(uname.lower())
        if arch:
            allowed_refs.add(arch.lower())
        if peak:
            allowed_refs.add(peak.lower())
        for lang in meta.get("primary_stack") or []:
            if str(lang).strip():
                allowed_refs.add(str(lang).strip().lower())

    valid_refs: List[str] = []
    hallucinated_refs: List[str] = []

    for bullet in [*explanation.why_you_fit, *explanation.why_they_might_join]:
        kept_for_bullet: List[str] = []
        for ref in bullet.evidence_refs:
            norm = ref.strip().lower()
            if not norm:
                continue
            if norm in allowed_refs:
                kept_for_bullet.append(ref)
                if norm in allowed_repos_lower and ref not in valid_refs:
                    valid_refs.append(ref)
            else:
                hallucinated_refs.append(ref)
        bullet.evidence_refs = kept_for_bullet

        # Check for unverified owner/repo references embedded directly in claim prose
        claim_without_urls = re.sub(r"https?://\S+", "", bullet.claim)
        for slug in re.findall(
            r"(?<![./:])\b[a-zA-Z][a-zA-Z0-9_-]{1,}/[a-zA-Z][a-zA-Z0-9_.-]{1,}\b",
            claim_without_urls,
        ):
            owner_part, repo_part = slug.split("/", 1)
            if owner_part.isupper() and repo_part.isupper() and len(owner_part) <= 4:
                continue
            if slug.lower() not in allowed_repos_lower:
                hallucinated_refs.append(slug)

    grounding_verified = len(hallucinated_refs) == 0
    return grounding_verified, valid_refs, hallucinated_refs


def _builder_to_context(builder: Builder) -> Dict[str, Any]:
    metrics = (builder.raw_signals or {}).get("metrics") or {}
    sorted_repos = sorted(
        builder.repos or [],
        key=lambda r: (r.stars * 2 + r.commits_90d, not r.is_fork),
        reverse=True,
    )
    return {
        "id": str(builder.id),
        "github_username": builder.github_username,
        "display_name": builder.display_name,
        "bio": builder.bio,
        "location": builder.location,
        "timezone_offset": builder.timezone_offset,
        "max_tz_diff_hours": builder.max_tz_diff_hours,
        "remote_ok": builder.remote_ok,
        "commitment_level": builder.commitment_level,
        "equity_expectation": builder.equity_expectation,
        "archetype": builder.archetype,
        "execution_score": builder.execution_score,
        "peak_coding_hours": builder.peak_coding_hours,
        "primary_stack": list(builder.primary_stack or []),
        "domain_obsessions": list(builder.domain_obsessions or []),
        "commits_90d": metrics.get("commits_90d", 0),
        "shipped_ratio": metrics.get("shipped_ratio", 0.0),
        "repos": [
            {
                "name": r.name,
                "full_name": r.full_name,
                "description": r.description,
                "language": r.language,
                "stars": r.stars,
                "forks": r.forks,
                "is_fork": r.is_fork,
                "commits_90d": r.commits_90d,
                "readme_score": r.readme_score,
                "html_url": r.html_url,
            }
            for r in sorted_repos[:6]
        ],
    }


async def generate_match_explanation(
    source_ctx: Dict[str, Any],
    target_ctx: Dict[str, Any],
    memories: List[Dict[str, Any]],
    llm: Optional[LLMClient] = None,
) -> Tuple[MatchExplanation, bool, List[str]]:
    client = llm or get_llm_client()
    payload = {
        "source": source_ctx,
        "target": target_ctx,
        "memories": memories[:6],
    }
    prompt = (
        "Produce a grounded MatchExplanation for these two builders.\n"
        f"CONTEXT_JSON:\n{json.dumps(payload, default=str)}"
    )
    explanation = await client.generate_structured(
        prompt=prompt,
        system_prompt=MATCH_SYSTEM_PROMPT,
        response_model=MatchExplanation,
    )
    verified, cited_repos, _hallucinated = verify_grounding(
        explanation=explanation,
        source_repos=source_ctx.get("repos") or [],
        target_repos=target_ctx.get("repos") or [],
        source_meta=source_ctx,
        target_meta=target_ctx,
    )
    return explanation, verified, cited_repos


async def rank_matches_for_builder(
    session: AsyncSession,
    source_builder_id: UUID,
    limit: int = 8,
    persist: bool = True,
    llm: Optional[LLMClient] = None,
) -> List[RankedCandidate]:
    source = (
        await session.execute(
            select(Builder)
            .options(selectinload(Builder.repos), selectinload(Builder.memories))
            .where(Builder.id == source_builder_id)
        )
    ).scalar_one_or_none()
    if source is None:
        raise ValueError(f"Builder {source_builder_id} not found")

    active_memories = [m for m in source.memories if m.active]
    red_line_tags: List[str] = []
    positive_memories: List[Dict[str, Any]] = []
    for m in active_memories:
        if m.category == "red_line":
            red_line_tags.extend(m.tags or [m.content])
        else:
            positive_memories.append(
                {"category": m.category, "content": m.content, "tags": list(m.tags or [])}
            )

    conditions = [Builder.id != source.id]
    if source.commitment_level != "any":
        conditions.append(Builder.commitment_level == source.commitment_level)
    if source.equity_expectation != "flexible":
        conditions.append(
            or_(
                Builder.equity_expectation == source.equity_expectation,
                Builder.equity_expectation == "flexible",
            )
        )
    if not source.remote_ok or source.max_tz_diff_hours < 12:
        conditions.append(
            func.abs(Builder.timezone_offset - source.timezone_offset) <= source.max_tz_diff_hours
        )

    stmt = (
        select(Builder)
        .options(selectinload(Builder.repos))
        .where(and_(*conditions))
    )
    if source.complement_embedding is not None:
        stmt = stmt.order_by(Builder.dna_embedding.cosine_distance(source.complement_embedding))
    stmt = stmt.limit(max(20, limit * 4))

    candidates = (await session.execute(stmt)).scalars().all()
    source_ctx = _builder_to_context(source)

    scored: List[Tuple[float, float, Dict[str, float], Builder, Dict[str, Any]]] = []
    for target in candidates:
        target_ctx = _builder_to_context(target)
        if not passes_dealbreakers(source_ctx, target_ctx, red_line_tags=red_line_tags):
            continue

        profile_blob = " ".join(
            [
                target.archetype,
                target.bio,
                " ".join(target.primary_stack or []),
                " ".join(target.domain_obsessions or []),
                " ".join(f"{r.name} {r.description}" for r in target.repos),
            ]
        )
        total_score, comp_score, breakdown = compute_bidirectional_score(
            source_dna_vec=source.dna_embedding,
            source_comp_vec=source.complement_embedding,
            target_dna_vec=target.dna_embedding,
            target_comp_vec=target.complement_embedding,
            source_dna=source.builder_dna or {},
            source_archetype=source.archetype,
            target_archetype=target.archetype,
            target_execution_score=target.execution_score,
            target_profile_blob=profile_blob,
            positive_memories=positive_memories,
            target_shipped_ratio=float(target_ctx.get("shipped_ratio", 1.0)),
        )
        scored.append((total_score, comp_score, breakdown, target, target_ctx))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_scored = scored[:limit]

    if persist:
        await session.execute(
            delete(MatchRecord).where(MatchRecord.source_builder_id == source.id)
        )

    results: List[RankedCandidate] = []
    for total_score, comp_score, breakdown, target, target_ctx in top_scored:
        explanation, verified, cited_repos = await generate_match_explanation(
            source_ctx=source_ctx,
            target_ctx=target_ctx,
            memories=positive_memories,
            llm=llm,
        )
        if persist:
            session.add(
                MatchRecord(
                    source_builder_id=source.id,
                    target_builder_id=target.id,
                    total_score=total_score,
                    complementarity_score=comp_score,
                    score_breakdown=breakdown,
                    why_you_fit=[b.model_dump() for b in explanation.why_you_fit],
                    why_they_might_join=[b.model_dump() for b in explanation.why_they_might_join],
                    cited_repos=cited_repos,
                    grounding_verified=verified,
                )
            )
        results.append(
            RankedCandidate(
                target_builder_id=target.id,
                github_username=target.github_username,
                display_name=target.display_name,
                avatar_url=target.avatar_url,
                location=target.location,
                timezone_offset=target.timezone_offset,
                commitment_level=target.commitment_level,
                equity_expectation=target.equity_expectation,
                archetype=target.archetype,
                execution_score=target.execution_score,
                peak_coding_hours=target.peak_coding_hours,
                primary_stack=list(target.primary_stack or []),
                domain_obsessions=list(target.domain_obsessions or []),
                total_score=total_score,
                complementarity_score=comp_score,
                score_breakdown=breakdown,
                why_you_fit=explanation.why_you_fit,
                why_they_might_join=explanation.why_they_might_join,
                cited_repos=cited_repos,
                grounding_verified=verified,
                summary=explanation.summary,
                top_repos=target_ctx["repos"][:3],
            )
        )

    if persist:
        await session.commit()
    return results
