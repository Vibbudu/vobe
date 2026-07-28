from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class IngestBuilderRequest(BaseModel):
    """Payload for ingesting a single builder profile."""
    github_username: str = Field(min_length=1, max_length=100)
    x_handle: Optional[str] = None
    portfolio_url: Optional[str] = None
    indiehackers_url: Optional[str] = None
    producthunt_url: Optional[str] = None
    location: Optional[str] = None
    timezone_offset: int = Field(default=0, ge=-12, le=14)
    max_tz_diff_hours: int = Field(default=6, ge=0, le=24)
    remote_ok: bool = True
    commitment_level: str = "full_time"
    role_seeking: str = "any"
    equity_expectation: str = "equal_split"


class BatchIngestRequest(BaseModel):
    """Payload for batch-ingesting up to 25 GitHub usernames."""
    usernames: List[str] = Field(min_length=1, max_length=25)
    timezone_offset: int = Field(default=0, ge=-12, le=14)
    max_tz_diff_hours: int = Field(default=8, ge=0, le=24)
    remote_ok: bool = True
    commitment_level: str = "full_time"
    equity_expectation: str = "equal_split"


class UpdateDealbreakersRequest(BaseModel):
    location: Optional[str] = None
    timezone_offset: Optional[int] = Field(default=None, ge=-12, le=14)
    max_tz_diff_hours: Optional[int] = Field(default=None, ge=0, le=24)
    remote_ok: Optional[bool] = None
    commitment_level: Optional[str] = None
    role_seeking: Optional[str] = None
    equity_expectation: Optional[str] = None


class RepoOut(BaseModel):
    id: UUID
    name: str
    full_name: str
    description: str
    language: str
    stars: int
    forks: int
    is_fork: bool
    commits_90d: int
    readme_score: float
    html_url: str


class MemoryOut(BaseModel):
    id: UUID
    category: str
    content: str
    tags: List[str]
    created_at: datetime


class BuilderSummaryOut(BaseModel):
    id: UUID
    github_username: str
    display_name: str
    avatar_url: str
    location: str
    timezone_offset: int
    max_tz_diff_hours: int
    remote_ok: bool
    commitment_level: str
    role_seeking: str
    equity_expectation: str
    archetype: str
    execution_score: float
    peak_coding_hours: str
    primary_stack: List[str]
    domain_obsessions: List[str]


class BuilderDetailOut(BuilderSummaryOut):
    bio: str
    x_handle: Optional[str] = None
    portfolio_url: Optional[str] = None
    indiehackers_url: Optional[str] = None
    producthunt_url: Optional[str] = None
    raw_signals: Dict[str, Any]
    builder_dna: Dict[str, Any]
    repos: List[RepoOut] = Field(default_factory=list)
    memories: List[MemoryOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ChatTurnRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class CreateIntroRequest(BaseModel):
    requester_id: UUID
    target_id: UUID
    note: str = ""


class RespondIntroRequest(BaseModel):
    accept: bool


class SimulatePaymentRequest(BaseModel):
    provider: str = "stripe"
