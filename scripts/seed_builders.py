from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

# Allow direct execution from repository root as well as inside Docker (/app)
ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if BACKEND_DIR.exists() and str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from vobe.db.session import AsyncSessionLocal, init_db
from vobe.evals.runner import run_eval_suite
from vobe.ingest.pipeline import IngestedRepo, IngestedSignals, ingest_builder_signals
from vobe.profile.dna import DealbreakerInput, upsert_ingested_builder

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("vobe.seed")

SEED_PROFILES: List[Dict[str, Any]] = [
    {
        "github_username": "mitchellh",
        "display_name": "Mitchell Hashimoto",
        "location": "Los Angeles, CA",
        "timezone_offset": -8,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "product_design",
        "portfolio_url": "https://mitchellh.com",
        "fallback": {
            "bio": "Systems programmer building Ghostty, Zig tools, and developer infrastructure.",
            "primary_stack": ["Zig", "Go", "Rust", "C"],
            "commits_90d": 180,
            "shipped_repos": 42,
            "peak_coding_hours": "16:00-20:00 UTC (Evening)",
            "repos": [
                ("ghostty", "Zig", 26000, 120, "Fast, feature-rich, cross-platform terminal emulator"),
                ("libxev", "Zig", 2800, 48, "Cross-platform event loop library in Zig"),
            ],
        },
    },
    {
        "github_username": "shadcn",
        "display_name": "shadcn",
        "location": "New York, NY",
        "timezone_offset": -5,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "backend_infra",
        "portfolio_url": "https://ui.shadcn.com",
        "fallback": {
            "bio": "Design engineer building accessible React UI components and design systems.",
            "primary_stack": ["TypeScript", "React", "CSS", "Tailwind"],
            "commits_90d": 140,
            "shipped_repos": 28,
            "peak_coding_hours": "12:00-16:00 UTC (Afternoon)",
            "repos": [
                ("ui", "TypeScript", 78000, 95, "Accessible and customizable React UI components"),
                ("taxonomy", "TypeScript", 18000, 22, "Open source Next.js app router example"),
            ],
        },
    },
    {
        "github_username": "charliermarsh",
        "display_name": "Charlie Marsh",
        "location": "New York, NY",
        "timezone_offset": -5,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "growth_gtm",
        "portfolio_url": "https://crmarsh.com",
        "fallback": {
            "bio": "Building Ruff and uv: high-speed Python developer tooling in Rust.",
            "primary_stack": ["Rust", "Python", "TypeScript"],
            "commits_90d": 195,
            "shipped_repos": 24,
            "peak_coding_hours": "16:00-20:00 UTC (Evening)",
            "repos": [
                ("ruff", "Rust", 34000, 110, "Extremely fast Python linter and code formatter in Rust"),
                ("uv", "Rust", 32000, 120, "Fast Python package and project manager written in Rust"),
            ],
        },
    },
    {
        "github_username": "emilkowalski",
        "display_name": "Emil Kowalski",
        "location": "Warsaw, PL",
        "timezone_offset": 1,
        "commitment_level": "full_time",
        "equity_expectation": "flexible",
        "role_seeking": "backend_infra",
        "portfolio_url": "https://emilkowal.ski",
        "fallback": {
            "bio": "Design engineer crafting tactile web interactions, Sonner, and Vaul.",
            "primary_stack": ["TypeScript", "React", "CSS"],
            "commits_90d": 94,
            "shipped_repos": 19,
            "peak_coding_hours": "12:00-16:00 UTC (Afternoon)",
            "repos": [
                ("sonner", "TypeScript", 9100, 42, "Opinionated toast component for React"),
                ("vaul", "TypeScript", 6400, 31, "Unstyled drawer component for React"),
            ],
        },
    },
    {
        "github_username": "simonw",
        "display_name": "Simon Willison",
        "location": "San Francisco, CA",
        "timezone_offset": -8,
        "commitment_level": "full_time",
        "equity_expectation": "flexible",
        "role_seeking": "product_design",
        "portfolio_url": "https://simonwillison.net",
        "fallback": {
            "bio": "Creator of Datasette and llm CLI tools for exploring structured data and AI.",
            "primary_stack": ["Python", "SQL", "JavaScript"],
            "commits_90d": 210,
            "shipped_repos": 95,
            "peak_coding_hours": "20:00-24:00 UTC (Night)",
            "repos": [
                ("datasette", "Python", 9600, 88, "Open source multi-tool for exploring and publishing data"),
                ("llm", "Python", 6100, 94, "CLI utility and Python library for interacting with LLMs"),
            ],
        },
    },
    {
        "github_username": "karpathy",
        "display_name": "Andrej Karpathy",
        "location": "San Francisco, CA",
        "timezone_offset": -8,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "product_design",
        "fallback": {
            "bio": "AI researcher and educator building minimal neural net and LLM training engines.",
            "primary_stack": ["Python", "C", "CUDA"],
            "commits_90d": 78,
            "shipped_repos": 34,
            "peak_coding_hours": "20:00-24:00 UTC (Night)",
            "repos": [
                ("nanoGPT", "Python", 39000, 38, "Simplest, fastest repository for training GPTs"),
                ("llm.c", "C", 24000, 62, "LLM training in simple, pure C/CUDA"),
            ],
        },
    },
    {
        "github_username": "tiangolo",
        "display_name": "Sebastián Ramírez",
        "location": "Berlin, DE",
        "timezone_offset": 1,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "growth_gtm",
        "portfolio_url": "https://tiangolo.com",
        "fallback": {
            "bio": "Creator of FastAPI, Typer, and SQLModel for ergonomic Python backends.",
            "primary_stack": ["Python", "TypeScript", "SQL"],
            "commits_90d": 112,
            "shipped_repos": 38,
            "peak_coding_hours": "12:00-16:00 UTC (Afternoon)",
            "repos": [
                ("fastapi", "Python", 79000, 74, "Modern, high-performance Python web framework"),
                ("sqlmodel", "Python", 15000, 39, "SQL databases in Python designed for simplicity"),
            ],
        },
    },
    {
        "github_username": "leerob",
        "display_name": "Lee Robinson",
        "location": "Des Moines, IA",
        "timezone_offset": -6,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "backend_infra",
        "portfolio_url": "https://leerob.io",
        "fallback": {
            "bio": "Full-stack product builder focused on Next.js developer workflows and education.",
            "primary_stack": ["TypeScript", "React", "CSS"],
            "commits_90d": 105,
            "shipped_repos": 41,
            "peak_coding_hours": "16:00-20:00 UTC (Evening)",
            "repos": [
                ("leerob.io", "TypeScript", 7600, 64, "Personal site and engineering writing in Next.js"),
                ("next-saas-starter", "TypeScript", 9200, 52, "SaaS starter kit with Stripe and Postgres"),
            ],
        },
    },
    {
        "github_username": "rauchg",
        "display_name": "Guillermo Rauch",
        "location": "San Francisco, CA",
        "timezone_offset": -8,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "ai_ml",
        "portfolio_url": "https://rauchg.com",
        "fallback": {
            "bio": "Builder of developer cloud workflows, real-time web protocols, and frontend DX.",
            "primary_stack": ["TypeScript", "JavaScript", "Go"],
            "commits_90d": 64,
            "shipped_repos": 58,
            "peak_coding_hours": "20:00-24:00 UTC (Night)",
            "repos": [
                ("slackin", "JavaScript", 6900, 12, "Public Slack invitation server"),
                ("ms", "JavaScript", 5100, 14, "Tiny millisecond conversion utility"),
            ],
        },
    },
    {
        "github_username": "sindresorhus",
        "display_name": "Sindre Sorhus",
        "location": "Remote",
        "timezone_offset": 1,
        "commitment_level": "part_time",
        "equity_expectation": "flexible",
        "role_seeking": "growth_gtm",
        "portfolio_url": "https://sindresorhus.com",
        "fallback": {
            "bio": "Open-source developer crafting focused macOS apps and TypeScript CLI utilities.",
            "primary_stack": ["Swift", "TypeScript", "JavaScript"],
            "commits_90d": 240,
            "shipped_repos": 110,
            "peak_coding_hours": "08:00-12:00 UTC (Morning)",
            "repos": [
                ("awesome", "Markdown", 335000, 82, "Curated lists about all kinds of interesting topics"),
                ("ky", "TypeScript", 13000, 44, "Tiny and elegant HTTP client based on Fetch"),
            ],
        },
    },
    {
        "github_username": "BurntSushi",
        "display_name": "Andrew Gallant",
        "location": "Boston, MA",
        "timezone_offset": -5,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "product_design",
        "portfolio_url": "https://burntsushi.net",
        "fallback": {
            "bio": "Systems and Rust tooling author building ripgrep, regex engines, and parsers.",
            "primary_stack": ["Rust", "Go", "C"],
            "commits_90d": 116,
            "shipped_repos": 54,
            "peak_coding_hours": "16:00-20:00 UTC (Evening)",
            "repos": [
                ("ripgrep", "Rust", 49000, 68, "Fast line-oriented regex search CLI in Rust"),
                ("xsv", "Rust", 9600, 18, "Fast CSV command line toolkit written in Rust"),
            ],
        },
    },
    {
        "github_username": "dtolnay",
        "display_name": "David Tolnay",
        "location": "San Francisco, CA",
        "timezone_offset": -8,
        "commitment_level": "part_time",
        "equity_expectation": "flexible",
        "role_seeking": "growth_gtm",
        "fallback": {
            "bio": "Author of foundational Rust serialization, macro, and error-handling crates.",
            "primary_stack": ["Rust", "C++"],
            "commits_90d": 154,
            "shipped_repos": 62,
            "peak_coding_hours": "20:00-24:00 UTC (Night)",
            "repos": [
                ("serde", "Rust", 9400, 44, "Serialization framework for Rust"),
                ("anyhow", "Rust", 5600, 32, "Flexible concrete Error type for Rust applications"),
            ],
        },
    },
    {
        "github_username": "antirez",
        "display_name": "Salvatore Sanfilippo",
        "location": "Sicily, IT",
        "timezone_offset": 1,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "product_design",
        "fallback": {
            "bio": "Systems engineer writing in-memory data stores, editors, and C embedded tools.",
            "primary_stack": ["C", "Python"],
            "commits_90d": 92,
            "shipped_repos": 46,
            "peak_coding_hours": "08:00-12:00 UTC (Morning)",
            "repos": [
                ("kilo", "C", 7900, 28, "Text editor in less than 1000 LOC with syntax highlight"),
                ("linenoise", "C", 3900, 19, "Small self-contained alternative to readline"),
            ],
        },
    },
    {
        "github_username": "yyx990803",
        "display_name": "Evan You",
        "location": "Singapore",
        "timezone_offset": 8,
        "commitment_level": "full_time",
        "equity_expectation": "flexible",
        "role_seeking": "growth_gtm",
        "fallback": {
            "bio": "Creator of Vue and Vite; focused on frontend build tooling and developer ergonomics.",
            "primary_stack": ["TypeScript", "Rust", "JavaScript"],
            "commits_90d": 132,
            "shipped_repos": 49,
            "peak_coding_hours": "04:00-08:00 UTC (Early Morning)",
            "repos": [
                ("vite", "TypeScript", 69000, 72, "Next generation frontend build tooling"),
                ("vue", "TypeScript", 48000, 46, "Progressive JavaScript UI framework"),
            ],
        },
    },
    {
        "github_username": "jaredpalmer",
        "display_name": "Jared Palmer",
        "location": "New York, NY",
        "timezone_offset": -5,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "ai_ml",
        "fallback": {
            "bio": "Product-minded tools builder behind Turborepo, Formik, and TSDX.",
            "primary_stack": ["TypeScript", "Go", "Rust"],
            "commits_90d": 71,
            "shipped_repos": 36,
            "peak_coding_hours": "16:00-20:00 UTC (Evening)",
            "repos": [
                ("formik", "TypeScript", 34000, 18, "Build forms in React without the tears"),
                ("tsdx", "TypeScript", 10800, 14, "Zero-config CLI for TypeScript package development"),
            ],
        },
    },
    {
        "github_username": "kentcdodds",
        "display_name": "Kent C. Dodds",
        "location": "Salt Lake City, UT",
        "timezone_offset": -7,
        "commitment_level": "hackathon",
        "equity_expectation": "flexible",
        "role_seeking": "backend_infra",
        "portfolio_url": "https://kentcdodds.com",
        "fallback": {
            "bio": "Full-stack React educator and testing tools author building practical web apps.",
            "primary_stack": ["TypeScript", "JavaScript", "React"],
            "commits_90d": 84,
            "shipped_repos": 68,
            "peak_coding_hours": "16:00-20:00 UTC (Evening)",
            "repos": [
                ("testing-library", "TypeScript", 19000, 31, "User-centric DOM and React testing utilities"),
                ("epic-stack", "TypeScript", 4700, 49, "Full-stack web application starter with tests"),
            ],
        },
    },
    {
        "github_username": "swyx",
        "display_name": "Shawn Wang",
        "location": "San Francisco, CA",
        "timezone_offset": -8,
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "role_seeking": "backend_infra",
        "portfolio_url": "https://swyx.io",
        "fallback": {
            "bio": "AI engineering organizer, SaaS community builder, and full-stack product writer.",
            "primary_stack": ["TypeScript", "Python", "Markdown"],
            "commits_90d": 68,
            "shipped_repos": 44,
            "peak_coding_hours": "20:00-24:00 UTC (Night)",
            "repos": [
                ("ai-notes", "Python", 4200, 52, "Latent space engineering notes and AI evaluation links"),
                ("spark-joy", "TypeScript", 5400, 28, "Design tips and SaaS launch polish checklist"),
            ],
        },
    },
    {
        "github_username": "t3dotgg",
        "display_name": "Theo Browne",
        "location": "San Francisco, CA",
        "timezone_offset": -8,
        "commitment_level": "hackathon",
        "equity_expectation": "flexible",
        "role_seeking": "backend_infra",
        "portfolio_url": "https://t3.gg",
        "fallback": {
            "bio": "High-distribution product creator building TypeScript SaaS tools and launch funnels.",
            "primary_stack": ["TypeScript", "React", "Next.js"],
            "commits_90d": 89,
            "shipped_repos": 26,
            "peak_coding_hours": "20:00-24:00 UTC (Night)",
            "repos": [
                ("uploadthing", "TypeScript", 5800, 46, "File uploads for modern TypeScript developers"),
                ("create-t3-app", "TypeScript", 25000, 38, "Modular full-stack TypeScript app scaffolder"),
            ],
        },
    },
]


def _build_snapshot_signals(spec: Dict[str, Any]) -> IngestedSignals:
    fb = spec["fallback"]
    username = spec["github_username"]
    repos = [
        IngestedRepo(
            name=name,
            full_name=f"{username}/{name}",
            description=desc,
            language=lang,
            stars=stars,
            forks=max(5, stars // 12),
            is_fork=False,
            commits_90d=commits,
            readme_score=84.0,
            readme_excerpt=desc,
            html_url=f"https://github.com/{username}/{name}",
        )
        for name, lang, stars, commits, desc in fb["repos"]
    ]
    total_stars = sum(r.stars for r in repos)
    return IngestedSignals(
        github_username=username,
        display_name=spec["display_name"],
        avatar_url=f"https://avatars.githubusercontent.com/{username}",
        bio=fb["bio"],
        location=spec["location"],
        portfolio_url=spec.get("portfolio_url"),
        primary_stack=fb["primary_stack"],
        metrics={
            "total_repos": fb["shipped_repos"] + 3,
            "shipped_repos": fb["shipped_repos"],
            "forked_repos": 3,
            "shipped_ratio": round(fb["shipped_repos"] / (fb["shipped_repos"] + 3), 3),
            "commits_90d": fb["commits_90d"],
            "annual_commits": fb["commits_90d"] * 4,
            "weekly_avg_commits": round(fb["commits_90d"] / 13.0, 1),
            "peak_coding_hours": fb["peak_coding_hours"],
            "total_stars": total_stars,
            "avg_readme_score": 84.0,
            "graphql_used": False,
        },
        repos=repos,
        social={"source": "snapshot_fallback"},
    )


async def seed_all() -> None:
    await init_db()
    sem = asyncio.Semaphore(2)
    results: List[str] = []

    async def process_one(spec: Dict[str, Any]) -> None:
        username = spec["github_username"]
        source_mode = "live"
        async with sem:
            try:
                signals = await ingest_builder_signals(
                    github_username=username,
                    portfolio_url=spec.get("portfolio_url"),
                )
            except Exception as exc:
                logger.info("Using snapshot for @%s (%s)", username, exc)
                signals = _build_snapshot_signals(spec)
                source_mode = "snapshot"

            dealbreakers = DealbreakerInput(
                location=spec["location"],
                timezone_offset=spec["timezone_offset"],
                max_tz_diff_hours=10,
                remote_ok=True,
                commitment_level=spec["commitment_level"],
                role_seeking=spec["role_seeking"],
                equity_expectation=spec["equity_expectation"],
            )

            async with AsyncSessionLocal() as session:
                builder = await upsert_ingested_builder(session, signals, dealbreakers)
                top_repo = builder.repos[0].name if builder.repos else "none"
                results.append(
                    f"{builder.github_username:<16} | {builder.archetype:<28} | "
                    f"{builder.execution_score:>5.1f} | {builder.commitment_level:<10} | "
                    f"{source_mode:<8} | {top_repo}"
                )

    await asyncio.gather(*(process_one(spec) for spec in SEED_PROFILES))

    async with AsyncSessionLocal() as session:
        report = await run_eval_suite(session=session)

    logger.info("")
    logger.info("Seeded %d builders into VOBE:", len(results))
    logger.info("-" * 92)
    for line in sorted(results):
        logger.info(line)
    logger.info("-" * 92)
    logger.info(
        "Initial eval run recorded (%s): precision@3=%.2f, hallucination=%.2f, compliance=%.2f",
        report.model_name,
        report.precision_at_3,
        report.hallucination_rate,
        report.dealbreaker_compliance,
    )


if __name__ == "__main__":
    asyncio.run(seed_all())
