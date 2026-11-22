from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Builder(Base):
    __tablename__ = "builders"
    __table_args__ = (
        Index(
            "ix_builders_dealbreakers",
            "commitment_level",
            "timezone_offset",
            "equity_expectation",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    github_username: Mapped[str] = mapped_column(Text, unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    avatar_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    bio: Mapped[str] = mapped_column(Text, nullable=False, default="")
    location: Mapped[str] = mapped_column(Text, nullable=False, default="Remote")
    timezone_offset: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_tz_diff_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    remote_ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    commitment_level: Mapped[str] = mapped_column(Text, nullable=False, default="full_time")
    role_seeking: Mapped[str] = mapped_column(Text, nullable=False, default="any")
    equity_expectation: Mapped[str] = mapped_column(Text, nullable=False, default="equal_split")

    x_handle: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    portfolio_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    indiehackers_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    producthunt_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    archetype: Mapped[str] = mapped_column(Text, nullable=False, default="Full-Stack Product Shipper")
    execution_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    peak_coding_hours: Mapped[str] = mapped_column(Text, nullable=False, default="Unknown")
    primary_stack: Mapped[List[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    domain_obsessions: Mapped[List[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)

    raw_signals: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    builder_dna: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    dna_embedding: Mapped[Optional[List[float]]] = mapped_column(Vector(768), nullable=True)
    complement_embedding: Mapped[Optional[List[float]]] = mapped_column(Vector(768), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    repos: Mapped[List["BuilderRepo"]] = relationship(
        "BuilderRepo", back_populates="builder", cascade="all, delete-orphan"
    )
    memories: Mapped[List["BuilderMemory"]] = relationship(
        "BuilderMemory", back_populates="builder", cascade="all, delete-orphan"
    )


class BuilderRepo(Base):
    __tablename__ = "builder_repos"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    builder_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("builders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    language: Mapped[str] = mapped_column(Text, nullable=False, default="Unknown")
    stars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    forks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_fork: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    commits_90d: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    readme_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    readme_excerpt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    html_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    pushed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    builder: Mapped["Builder"] = relationship("Builder", back_populates="repos")


class BuilderMemory(Base):
    __tablename__ = "builder_memories"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    builder_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("builders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    category: Mapped[str] = mapped_column(Text, nullable=False, default="preference")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tags: Mapped[List[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    builder: Mapped["Builder"] = relationship("Builder", back_populates="memories")


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    builder_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("builders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tool_calls: Mapped[List[Dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MatchRecord(Base):
    __tablename__ = "matches"
    __table_args__ = (
        Index("ix_matches_source_score", "source_builder_id", "total_score"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_builder_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("builders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    target_builder_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("builders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    total_score: Mapped[float] = mapped_column(Float, nullable=False)
    complementarity_score: Mapped[float] = mapped_column(Float, nullable=False)
    score_breakdown: Mapped[Dict[str, float]] = mapped_column(JSONB, nullable=False, default=dict)
    why_you_fit: Mapped[List[Dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    why_they_might_join: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    cited_repos: Mapped[List[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    grounding_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class IntroRequest(Base):
    __tablename__ = "intro_requests"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    requester_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("builders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    target_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("builders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending_target")
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    payment_provider: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    amount_minor: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payment_ref: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    intro_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    unlocked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    model_name: Mapped[str] = mapped_column(Text, nullable=False)
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False)
    precision_at_3: Mapped[float] = mapped_column(Float, nullable=False)
    ndcg_at_3: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    mrr: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    hallucination_rate: Mapped[float] = mapped_column(Float, nullable=False)
    citation_grounding_rate: Mapped[float] = mapped_column(Float, nullable=False)
    dealbreaker_compliance: Mapped[float] = mapped_column(Float, nullable=False)
    memory_rerank_lift: Mapped[float] = mapped_column(Float, nullable=False)
    results: Mapped[List[Dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
