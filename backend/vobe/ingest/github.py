from __future__ import annotations

import asyncio
import base64
import copy
import logging
import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

GITHUB_REST_URL = "https://api.github.com"
GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"
PROFILE_CACHE_TTL_SECONDS = 900

# In-process TTL cache keyed by normalized GitHub handle to protect rate limits.
_PROFILE_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}


def clear_github_cache() -> None:
    _PROFILE_CACHE.clear()

HOUR_BUCKETS = [
    (0, 4, "00:00-04:00 UTC (Late Night)"),
    (4, 8, "04:00-08:00 UTC (Early Morning)"),
    (8, 12, "08:00-12:00 UTC (Morning)"),
    (12, 16, "12:00-16:00 UTC (Afternoon)"),
    (16, 20, "16:00-20:00 UTC (Evening)"),
    (20, 24, "20:00-24:00 UTC (Night)"),
]


def compute_shipped_ratio(repos: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(repos)
    if total == 0:
        return {"total_repos": 0, "shipped_repos": 0, "forked_repos": 0, "shipped_ratio": 0.0}
    shipped = sum(1 for r in repos if not r.get("fork", False))
    forked = total - shipped
    return {
        "total_repos": total,
        "shipped_repos": shipped,
        "forked_repos": forked,
        "shipped_ratio": round(shipped / total, 3),
    }


def compute_peak_coding_hours(events: List[Dict[str, Any]]) -> str:
    hours: List[int] = []
    for ev in events:
        if ev.get("type") not in ("PushEvent", "PullRequestEvent", "CreateEvent"):
            continue
        created_at = ev.get("created_at")
        if not created_at:
            continue
        try:
            dt = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
            hours.append(dt.hour)
        except ValueError:
            continue

    if not hours:
        return "Irregular / Private Commits"

    counts = Counter()
    for hr in hours:
        for start, end, label in HOUR_BUCKETS:
            if start <= hr < end:
                counts[label] += 1
                break
    return counts.most_common(1)[0][0]


def compute_readme_quality(readme_text: str) -> float:
    if not readme_text or not readme_text.strip():
        return 0.0

    text = readme_text.strip()
    length = len(text)
    score = 0.0

    # Length contribution (up to 30 pts)
    if length >= 1500:
        score += 30.0
    elif length >= 500:
        score += 20.0
    elif length >= 150:
        score += 10.0
    else:
        score += 4.0

    # Markdown section headings (up to 20 pts)
    headings = len(re.findall(r"^#{1,3}\s+.+", text, flags=re.MULTILINE))
    score += min(20.0, headings * 5.0)

    # Code / usage examples (up to 20 pts)
    fences = len(re.findall(r"```", text)) // 2
    score += min(20.0, fences * 10.0)

    # Key operational sections (up to 20 pts)
    lowered = text.lower()
    for keyword in ("install", "usage", "getting started", "architecture", "benchmark", "example"):
        if keyword in lowered:
            score += 4.0
    score = min(score, 90.0)

    # Links or demo media references (up to 10 pts)
    if "http://" in lowered or "https://" in lowered:
        score += 10.0

    return round(min(100.0, score), 1)


def compute_commit_velocity(
    events: List[Dict[str, Any]],
    graphql_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=90)
    push_commits = 0
    repo_commit_counts: Dict[str, int] = Counter()

    for ev in events:
        if ev.get("type") != "PushEvent":
            continue
        created_at = ev.get("created_at")
        if created_at:
            try:
                dt = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
                if dt < cutoff:
                    continue
            except ValueError:
                pass
        payload = ev.get("payload") or {}
        size = int(payload.get("size") or len(payload.get("commits") or []) or 1)
        push_commits += size
        repo_name = ((ev.get("repo") or {}).get("name") or "").split("/")[-1]
        if repo_name:
            repo_commit_counts[repo_name] += size

    annual_commits = push_commits
    if graphql_data:
        contrib = graphql_data.get("contributionsCollection") or {}
        annual_commits = int(contrib.get("totalCommitContributions") or push_commits)
        # Estimate 90d from annual if public event window is smaller
        if annual_commits > push_commits * 4:
            push_commits = max(push_commits, round(annual_commits / 4))

    return {
        "commits_90d": push_commits,
        "annual_commits": annual_commits,
        "weekly_avg": round(push_commits / 13.0, 1),
        "repo_commit_counts": dict(repo_commit_counts),
    }


class GitHubIngestor:
    """Async collector for GitHub REST v3 and optional GraphQL v4 builder signals."""

    def __init__(self, token: str = "") -> None:
        self.token = token.strip()

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "vobe-ingestor/1.0",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def _get_with_retry(
        self,
        client: httpx.AsyncClient,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        retries: int = 2,
    ) -> httpx.Response:
        last_exc: Optional[Exception] = None
        for attempt in range(retries + 1):
            try:
                resp = await client.get(url, params=params)
                remaining = resp.headers.get("X-RateLimit-Remaining")
                if remaining is not None and remaining.isdigit() and int(remaining) < 10:
                    logger.warning("GitHub API rate limit low: %s requests remaining", remaining)
                if resp.status_code >= 500 and attempt < retries:
                    await asyncio.sleep(0.4 * (2**attempt))
                    continue
                return resp
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt < retries:
                    await asyncio.sleep(0.4 * (2**attempt))
                    continue
                raise
        raise RuntimeError(f"GitHub request failed for {url}: {last_exc}")

    async def ingest(self, username: str, force_refresh: bool = False) -> Dict[str, Any]:
        clean_user = username.strip().lstrip("@")
        cache_key = clean_user.lower()
        if not force_refresh and cache_key in _PROFILE_CACHE:
            ts, cached_payload = _PROFILE_CACHE[cache_key]
            if (time.monotonic() - ts) < PROFILE_CACHE_TTL_SECONDS:
                return copy.deepcopy(cached_payload)

        async with httpx.AsyncClient(timeout=12.0, headers=self._headers()) as client:
            user_resp = await self._get_with_retry(client, f"{GITHUB_REST_URL}/users/{clean_user}")
            if user_resp.status_code == 404:
                raise ValueError(f"GitHub user '{clean_user}' was not found")
            if user_resp.status_code in (403, 429):
                raise RuntimeError("GitHub API rate limit exceeded; configure GITHUB_TOKEN")
            user_resp.raise_for_status()
            profile = user_resp.json()

            repos_resp, events_resp, graphql_data = await asyncio.gather(
                self._get_with_retry(
                    client,
                    f"{GITHUB_REST_URL}/users/{clean_user}/repos",
                    params={"per_page": 100, "sort": "pushed"},
                ),
                self._get_with_retry(
                    client,
                    f"{GITHUB_REST_URL}/users/{clean_user}/events/public",
                    params={"per_page": 100},
                ),
                self._fetch_graphql(client, clean_user),
            )

            repos_raw = repos_resp.json() if repos_resp.status_code == 200 else []
            events_raw = events_resp.json() if events_resp.status_code == 200 else []

            shipped_stats = compute_shipped_ratio(repos_raw)
            velocity = compute_commit_velocity(events_raw, graphql_data)
            peak_hours = compute_peak_coding_hours(events_raw)

            # Prioritize non-forked repos sorted by stars + recent push
            non_forks = [r for r in repos_raw if not r.get("fork", False)]
            non_forks.sort(
                key=lambda r: (
                    int(r.get("stargazers_count", 0)) * 3 + int(r.get("forks_count", 0)),
                    str(r.get("pushed_at", "")),
                ),
                reverse=True,
            )
            top_repos = non_forks[:8]

            # Fetch READMEs for top 6 shipped repos concurrently
            readme_tasks = [
                self._fetch_readme(client, clean_user, r.get("name", ""))
                for r in top_repos[:6]
            ]
            readmes = await asyncio.gather(*readme_tasks)

            lang_counts: Counter = Counter()
            for r in non_forks:
                lang = r.get("language")
                if lang:
                    lang_counts[lang] += max(1, int(r.get("stargazers_count", 0) > 0) * 2 + 1)

            primary_stack = [lang for lang, _ in lang_counts.most_common(6)]

            normalized_repos: List[Dict[str, Any]] = []
            readme_scores: List[float] = []
            repo_commits_map = velocity.get("repo_commit_counts", {})

            for idx, r in enumerate(top_repos):
                readme_text = readmes[idx] if idx < len(readmes) else ""
                readme_score = compute_readme_quality(readme_text)
                if idx < len(readmes):
                    readme_scores.append(readme_score)

                repo_name = r.get("name", "")
                commits_est = int(repo_commits_map.get(repo_name, 0))
                if commits_est == 0 and r.get("pushed_at"):
                    commits_est = max(1, min(20, int(r.get("stargazers_count", 0) > 5) * 6 + 2))

                normalized_repos.append(
                    {
                        "name": repo_name,
                        "full_name": r.get("full_name", f"{clean_user}/{repo_name}"),
                        "description": (r.get("description") or "").strip(),
                        "language": r.get("language") or "Unknown",
                        "stars": int(r.get("stargazers_count") or 0),
                        "forks": int(r.get("forks_count") or 0),
                        "is_fork": bool(r.get("fork", False)),
                        "commits_90d": commits_est,
                        "readme_score": readme_score,
                        "readme_excerpt": readme_text[:500].strip(),
                        "html_url": r.get("html_url") or f"https://github.com/{clean_user}/{repo_name}",
                        "pushed_at": r.get("pushed_at"),
                    }
                )

            total_stars = sum(int(r.get("stargazers_count") or 0) for r in non_forks)
            avg_readme = round(sum(readme_scores) / len(readme_scores), 1) if readme_scores else 0.0

            result = {
                "profile": {
                    "github_username": profile.get("login", clean_user),
                    "display_name": profile.get("name") or profile.get("login") or clean_user,
                    "avatar_url": profile.get("avatar_url") or "",
                    "bio": (profile.get("bio") or "").strip(),
                    "location": (profile.get("location") or "Remote").strip(),
                    "blog": (profile.get("blog") or "").strip(),
                    "twitter_username": (profile.get("twitter_username") or "").strip(),
                    "followers": int(profile.get("followers") or 0),
                    "public_repos": int(profile.get("public_repos") or 0),
                },
                "metrics": {
                    **shipped_stats,
                    "commits_90d": velocity["commits_90d"],
                    "annual_commits": velocity["annual_commits"],
                    "weekly_avg_commits": velocity["weekly_avg"],
                    "peak_coding_hours": peak_hours,
                    "total_stars": total_stars,
                    "avg_readme_score": avg_readme,
                    "graphql_used": graphql_data is not None,
                },
                "primary_stack": primary_stack,
                "repos": normalized_repos,
            }
            _PROFILE_CACHE[cache_key] = (time.monotonic(), copy.deepcopy(result))
            return result

    async def _fetch_readme(self, client: httpx.AsyncClient, owner: str, repo: str) -> str:
        if not repo:
            return ""
        try:
            resp = await client.get(f"{GITHUB_REST_URL}/repos/{owner}/{repo}/readme")
            if resp.status_code != 200:
                return ""
            data = resp.json()
            encoded = data.get("content", "")
            if not encoded:
                return ""
            return base64.b64decode(encoded).decode("utf-8", errors="ignore")
        except Exception:
            return ""

    async def _fetch_graphql(
        self, client: httpx.AsyncClient, username: str
    ) -> Optional[Dict[str, Any]]:
        if not self.token:
            return None
        query = """
        query($login: String!) {
          user(login: $login) {
            contributionsCollection {
              totalCommitContributions
              totalPullRequestContributions
            }
            pinnedItems(first: 4, types: REPOSITORY) {
              nodes {
                ... on Repository {
                  name
                  stargazerCount
                }
              }
            }
          }
        }
        """
        try:
            resp = await client.post(
                GITHUB_GRAPHQL_URL,
                json={"query": query, "variables": {"login": username}},
            )
            if resp.status_code != 200:
                return None
            body = resp.json()
            return (body.get("data") or {}).get("user")
        except Exception as exc:
            logger.debug("GraphQL fallback for %s: %s", username, exc)
            return None
