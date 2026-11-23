from __future__ import annotations

from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vobe.db.models import Builder, BuilderMemory, ChatMessage, ChatSession
from vobe.llm.client import LLMClient, get_llm_client
from vobe.profile.dna import refresh_complement_embedding
from vobe.rank.engine import RankedCandidate, rank_matches_for_builder

SCREENING_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "save_memory",
        "description": (
            "Persist a long-term preference, project idea, or hard red line discovered during "
            "the screening interview and recompute the builder's complement embedding."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": ["preference", "red_line", "project_idea", "dealbreaker"],
                },
                "content": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["category", "content", "tags"],
        },
    },
    {
        "name": "update_dealbreakers",
        "description": "Update hard SQL dealbreaker columns on the builder profile.",
        "parameters": {
            "type": "object",
            "properties": {
                "commitment_level": {
                    "type": "string",
                    "enum": ["hackathon", "part_time", "full_time", "any"],
                },
                "max_tz_diff_hours": {"type": "integer"},
                "equity_expectation": {
                    "type": "string",
                    "enum": ["equal_split", "flexible", "paid_or_equity"],
                },
                "role_seeking": {"type": "string"},
            },
        },
    },
    {
        "name": "preview_matches",
        "description": "Query the live two-sided ranker to preview updated top matches.",
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer"},
            },
        },
    },
]


class ScreeningAgent:
    """Stateful conversational interviewer with Postgres memory and live match re-ranking."""

    def __init__(self, llm: Optional[LLMClient] = None) -> None:
        self.llm = llm or get_llm_client()

    async def get_or_create_session(
        self, session: AsyncSession, builder_id: UUID
    ) -> ChatSession:
        existing = (
            await session.execute(
                select(ChatSession)
                .where(ChatSession.builder_id == builder_id)
                .order_by(ChatSession.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        chat_session = ChatSession(builder_id=builder_id)
        session.add(chat_session)
        await session.flush()
        return chat_session

    async def get_history(
        self, session: AsyncSession, builder_id: UUID
    ) -> Dict[str, Any]:
        chat_session = await self.get_or_create_session(session, builder_id)
        messages = (
            await session.execute(
                select(ChatMessage)
                .where(ChatMessage.session_id == chat_session.id)
                .order_by(ChatMessage.created_at.asc())
            )
        ).scalars().all()
        memories = (
            await session.execute(
                select(BuilderMemory)
                .where(
                    BuilderMemory.builder_id == builder_id,
                    BuilderMemory.active.is_(True),
                )
                .order_by(BuilderMemory.created_at.desc())
            )
        ).scalars().all()

        return {
            "session_id": chat_session.id,
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "tool_calls": m.tool_calls or [],
                    "created_at": m.created_at,
                }
                for m in messages
            ],
            "memories": [
                {
                    "id": mem.id,
                    "category": mem.category,
                    "content": mem.content,
                    "tags": list(mem.tags or []),
                    "created_at": mem.created_at,
                }
                for mem in memories
            ],
        }

    async def handle_turn(
        self,
        session: AsyncSession,
        builder_id: UUID,
        user_message: str,
    ) -> Dict[str, Any]:
        builder = (
            await session.execute(select(Builder).where(Builder.id == builder_id))
        ).scalar_one_or_none()
        if builder is None:
            raise ValueError(f"Builder {builder_id} not found")

        chat_session = await self.get_or_create_session(session, builder_id)
        user_msg_row = ChatMessage(
            session_id=chat_session.id,
            role="user",
            content=user_message.strip(),
            tool_calls=[],
        )
        session.add(user_msg_row)
        await session.flush()

        history_rows = (
            await session.execute(
                select(ChatMessage)
                .where(ChatMessage.session_id == chat_session.id)
                .order_by(ChatMessage.created_at.asc())
            )
        ).scalars().all()
        memory_rows = (
            await session.execute(
                select(BuilderMemory).where(
                    BuilderMemory.builder_id == builder_id,
                    BuilderMemory.active.is_(True),
                )
            )
        ).scalars().all()

        system_prompt = self._build_system_prompt(builder, memory_rows)
        llm_messages = [
            {"role": row.role, "content": row.content}
            for row in history_rows[-12:]
            if row.role in ("user", "assistant")
        ]

        llm_res = await self.llm.chat_with_tools(
            messages=llm_messages,
            system_prompt=system_prompt,
            tools=SCREENING_TOOLS,
        )

        executed_tools: List[Dict[str, Any]] = []
        preview_candidates: List[RankedCandidate] = []
        needs_embedding_refresh = False

        for call in llm_res.get("tool_calls") or []:
            name = call.get("name", "")
            args = call.get("arguments") or {}

            if name == "save_memory":
                category = str(args.get("category") or "preference")
                if category not in ("preference", "red_line", "project_idea", "dealbreaker"):
                    category = "preference"
                content = str(args.get("content") or user_message).strip()
                tags = [str(t).strip().lower() for t in (args.get("tags") or []) if str(t).strip()]
                mem = BuilderMemory(
                    builder_id=builder.id,
                    category=category,
                    content=content,
                    tags=tags,
                )
                session.add(mem)
                await session.flush()
                needs_embedding_refresh = True
                executed_tools.append(
                    {
                        "name": "save_memory",
                        "arguments": {"category": category, "content": content, "tags": tags},
                        "result": {"memory_id": str(mem.id)},
                    }
                )

            elif name == "update_dealbreakers":
                updated_fields: Dict[str, Any] = {}
                if args.get("commitment_level") in ("hackathon", "part_time", "full_time", "any"):
                    builder.commitment_level = str(args["commitment_level"])
                    updated_fields["commitment_level"] = builder.commitment_level
                if args.get("max_tz_diff_hours") is not None:
                    builder.max_tz_diff_hours = max(0, min(24, int(args["max_tz_diff_hours"])))
                    updated_fields["max_tz_diff_hours"] = builder.max_tz_diff_hours
                if args.get("equity_expectation") in ("equal_split", "flexible", "paid_or_equity"):
                    builder.equity_expectation = str(args["equity_expectation"])
                    updated_fields["equity_expectation"] = builder.equity_expectation
                if args.get("role_seeking"):
                    builder.role_seeking = str(args["role_seeking"])
                    updated_fields["role_seeking"] = builder.role_seeking
                    needs_embedding_refresh = True
                await session.flush()
                executed_tools.append(
                    {
                        "name": "update_dealbreakers",
                        "arguments": updated_fields,
                        "result": {"updated": list(updated_fields.keys())},
                    }
                )

            elif name == "preview_matches":
                if needs_embedding_refresh:
                    await refresh_complement_embedding(session, builder, llm=self.llm)
                    needs_embedding_refresh = False
                limit = max(1, min(5, int(args.get("limit") or 3)))
                preview_candidates = await rank_matches_for_builder(
                    session,
                    builder.id,
                    limit=limit,
                    persist=True,
                    llm=self.llm,
                )
                executed_tools.append(
                    {
                        "name": "preview_matches",
                        "arguments": {"limit": limit},
                        "result": {
                            "top": [
                                {
                                    "username": c.github_username,
                                    "archetype": c.archetype,
                                    "score": c.total_score,
                                }
                                for c in preview_candidates
                            ]
                        },
                    }
                )

        if needs_embedding_refresh:
            await refresh_complement_embedding(session, builder, llm=self.llm)

        if not preview_candidates:
            preview_candidates = await rank_matches_for_builder(
                session,
                builder.id,
                limit=3,
                persist=True,
                llm=self.llm,
            )

        reply_text = (llm_res.get("content") or "").strip()
        if not reply_text:
            top_names = ", ".join(
                f"@{c.github_username} ({int(round(c.total_score * 100))}%)"
                for c in preview_candidates[:3]
            )
            reply_text = (
                f"Saved your screening notes. Top complementary matches right now: {top_names}."
                if top_names
                else "Saved your screening notes. Tell me more about what you want to build."
            )

        assistant_msg = ChatMessage(
            session_id=chat_session.id,
            role="assistant",
            content=reply_text,
            tool_calls=executed_tools,
        )
        session.add(assistant_msg)
        await session.commit()

        active_memories = (
            await session.execute(
                select(BuilderMemory)
                .where(
                    BuilderMemory.builder_id == builder_id,
                    BuilderMemory.active.is_(True),
                )
                .order_by(BuilderMemory.created_at.desc())
            )
        ).scalars().all()

        return {
            "session_id": chat_session.id,
            "assistant_message": {
                "id": assistant_msg.id,
                "role": assistant_msg.role,
                "content": assistant_msg.content,
                "tool_calls": assistant_msg.tool_calls,
                "created_at": assistant_msg.created_at,
            },
            "memories": [
                {
                    "id": m.id,
                    "category": m.category,
                    "content": m.content,
                    "tags": list(m.tags or []),
                    "created_at": m.created_at,
                }
                for m in active_memories
            ],
            "top_matches": [c.model_dump() for c in preview_candidates[:3]],
        }

    def _build_system_prompt(
        self, builder: Builder, memories: List[BuilderMemory]
    ) -> str:
        mem_lines = "\n".join(
            f"- [{m.category}] {m.content} (tags: {', '.join(m.tags or [])})"
            for m in memories
        )
        return (
            "You are VOBE's co-founder screening interviewer. Uncover hidden preferences, "
            "technical red lines, commitment boundaries, and project ideas from the user. "
            "Whenever the user states a preference, red line, project idea, or dealbreaker change, "
            "call save_memory or update_dealbreakers and then preview_matches. "
            "Keep replies concise, direct, and plain-spoken without emojis or em dashes.\n\n"
            f"Builder: @{builder.github_username} ({builder.archetype})\n"
            f"Current commitment: {builder.commitment_level}, max tz diff: {builder.max_tz_diff_hours}h, "
            f"equity: {builder.equity_expectation}, role seeking: {builder.role_seeking}\n"
            f"Persisted memories:\n{mem_lines or 'None yet.'}"
        )
