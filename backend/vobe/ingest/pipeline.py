from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from vobe.config import get_settings
from vobe.ingest.github import GitHubIngestor
from vobe.ingest.social import SocialIngestor


class IngestedRepo(BaseModel):
    name: str
    full_name: str
    description: str = ""
    language: str = "Unknown"
    stars: int = 0
    forks: int = 0
    is_fork: bool = False
    commits_90d: int = 0
    readme_score: float = 0.0
    readme_excerpt: str = ""
    html_url: str = ""
    pushed_at: Optional[datetime] = None


class IngestedSignals(BaseModel):
    github_username: str
    display_name: str = ""
    avatar_url: str = ""
    bio: str = ""
    location: str = "Remote"
    x_handle: Optional[str] = None
    portfolio_url: Optional[str] = None
    indiehackers_url: Optional[str] = None
    producthunt_url: Optional[str] = None
    primary_stack: List[str] = Field(default_factory=list)
    metrics: Dict[str, Any] = Field(default_factory=dict)
    repos: List[IngestedRepo] = Field(default_factory=list)
    social: Dict[str, Any] = Field(default_factory=dict)


async def ingest_builder_signals(
    github_username: str,
    x_handle: Optional[str] = None,
    portfolio_url: Optional[str] = None,
    indiehackers_url: Optional[str] = None,
    producthunt_url: Optional[str] = None,
    github_token: Optional[str] = None,
    force_refresh: bool = False,
) -> IngestedSignals:
    settings = get_settings()
    token = github_token if github_token is not None else settings.github_token
    gh = GitHubIngestor(token=token)
    social = SocialIngestor()

    gh_data = await gh.ingest(github_username, force_refresh=force_refresh)
    profile = gh_data["profile"]

    resolved_portfolio = portfolio_url or (profile.get("blog") or None)
    resolved_x = x_handle or (profile.get("twitter_username") or None)

    social_data = await social.ingest(
        portfolio_url=resolved_portfolio,
        x_handle=resolved_x,
        indiehackers_url=indiehackers_url,
        producthunt_url=producthunt_url,
    )

    repos = [IngestedRepo.model_validate(r) for r in gh_data.get("repos", [])]

    return IngestedSignals(
        github_username=profile["github_username"],
        display_name=profile["display_name"],
        avatar_url=profile["avatar_url"],
        bio=profile["bio"],
        location=profile["location"],
        x_handle=resolved_x,
        portfolio_url=resolved_portfolio,
        indiehackers_url=indiehackers_url,
        producthunt_url=producthunt_url,
        primary_stack=gh_data.get("primary_stack", []),
        metrics=gh_data.get("metrics", {}),
        repos=repos,
        social={k: v for k, v in social_data.items() if v is not None},
    )


async def batch_ingest_usernames(
    usernames: List[str],
    concurrency: int = 4,
    github_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Ingest a batch of GitHub usernames with bounded concurrency."""
    sem = asyncio.Semaphore(max(1, concurrency))
    succeeded: List[IngestedSignals] = []
    failed: Dict[str, str] = {}

    async def _worker(handle: str) -> None:
        clean = handle.strip().lstrip("@")
        if not clean:
            return
        async with sem:
            try:
                signals = await ingest_builder_signals(clean, github_token=github_token)
                succeeded.append(signals)
            except Exception as exc:
                failed[clean] = str(exc)

    await asyncio.gather(*(_worker(u) for u in usernames))
    return {"succeeded": succeeded, "failed": failed}
