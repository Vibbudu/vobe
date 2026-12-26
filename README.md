# VOBE

VOBE is an AI-powered semantic matchmaker for startup co-founders and hackathon teammates. Instead of matching on self-written bios, VOBE ingests public proof-of-work signals (GitHub commit velocity, shipped vs. forked repositories, peak coding hours, README quality, and public social metadata), profiles builders into structured Builder DNA vectors, and ranks complementary partners using two-sided `pgvector` retrieval and hard SQL dealbreakers.

## Architecture

```mermaid
flowchart LR
    UI["Next.js Frontend (:3000)"] -->|REST JSON| API["FastAPI Backend (:8000)"]
    API --> Ingest["Proof-of-Work Ingestion Agent"]
    API --> Profile["Builder DNA Profiler (Pydantic)"]
    API --> Rank["Two-Sided Ranker (SQL + pgvector)"]
    API --> Chat["Screening Agent (Memory + Tools)"]
    API --> Intro["Double Opt-In + Webhook Stubs"]
    API --> Evals["Evals Suite & Citation Checker"]

    Ingest -->|REST/GraphQL| GH["GitHub API"]
    Ingest -->|HTTP/OG| Social["Portfolio / IH / PH / X"]

    Profile --> LLM["LLM Layer (Gemini 2.5 Flash / OpenAI / Mock)"]
    Rank --> LLM
    Chat --> LLM
    Evals --> LLM

    Profile --> DB[("PostgreSQL 16 + pgvector")]
    Rank --> DB
    Chat --> DB
    Intro --> DB
    Evals --> DB
```

## Core Components

- **Proof-of-Work Ingestion (`backend/vobe/ingest/`)**: Async GitHub REST v3 collector (with automatic GraphQL v4 upgrade when `GITHUB_TOKEN` is present), exponential retry backoff, a 15-minute TTL cache, bounded `Semaphore(4)` batch ingestion, and a lightweight HTML/OpenGraph/oEmbed fetcher for portfolios, IndieHackers, ProductHunt, and X.
- **Builder DNA Profiler (`backend/vobe/profile/`)**: Generates a Pydantic `BuilderDNA` profile (archetype, execution score penalized for low shipped-vs-forked ratios, shipping cadence, domain obsessions, blind spots, ideal complements) and stores dual 768-dim embeddings (`dna_embedding` and `complement_embedding`) in `pgvector`.
- **Two-Sided Ranker & Grounding Verifier (`backend/vobe/rank/`)**: Enforces hard SQL dealbreakers (commitment level, timezone delta, equity expectation, and red-line memory tags) before scoring a 5-factor complementarity breakdown (`forward_fit`, `reverse_fit`, `archetype_synergy`, `execution_trust`, `memory_alignment`). Every bullet in **Why You Fit** and **Why They Might Join You** is verified against real ingested repositories and metrics.
- **Stateful Screening Agent (`backend/vobe/chat/`)**: Conversational interviewer backed by Postgres (`chat_sessions`, `chat_messages`, `builder_memories`) with tool execution (`save_memory`, `update_dealbreakers`, `preview_matches`) that recomputes `complement_embedding` and re-ranks matches live.
- **Double Opt-In & Payment Webhooks (`backend/vobe/intro/`)**: Mutual acceptance workflow (`pending_target -> both_accepted -> unlocked`) with HMAC-SHA256 webhook verification for Stripe ($15) and Razorpay (INR 499), generating grounded Email and WhatsApp Cloud API intro payloads.
- **Eval & Observability Suite (`backend/vobe/evals/`)**: CLI runner, `/api/metrics` telemetry endpoint, and `/evals` web dashboard measuring Precision@3, NDCG@3, MRR, citation grounding, hallucination rate, dealbreaker compliance, and memory re-ranking lift.

## How It Works (Two-Stage Architecture)

1. **Stage 1: Index-Backed Candidate Retrieval (`SQL + pgvector HNSW`)**
   - Filters out incompatible builders using a composite B-tree index on `(commitment_level, timezone_offset, equity_expectation)` and active red-line tags from chat memory.
   - Orders remaining candidates by cosine distance (`<=>`) between the source builder's `complement_embedding` and candidate `dna_embedding` via `pgvector` HNSW indexes (`m=16`, `ef_construction=64`).
2. **Stage 2: 5-Factor Complementary Re-Ranking & Citation Grounding**
   - Scores every surviving pair across five normalized signals (`forward_fit`, `reverse_fit`, `archetype_synergy` from a calibrated 6x6 matrix, `execution_trust` weighted by shipped-repo ratio, and `memory_alignment`).
   - Generates structured **Why You Fit** and **Why They Might Join You** bullets and runs `verify_grounding` to strip or flag any unverified repository slug or metric before storing `MatchRecord`.

## Scaling and Reliability Design

- **Database Indexes & Connection Pool**: Composite SQL dealbreaker and match-lookup indexes alongside tuned async connection pooling (`pool_size=10`, `max_overflow=20`, `pool_recycle=1800`) and idempotent startup schema upgrades.
- **Resilient External Ingestion**: In-process 15-minute TTL cache per GitHub handle, transient 5xx/transport retry with exponential backoff, rate-limit header monitoring, and `POST /api/builders/ingest/batch` with bounded async concurrency.
- **Request Telemetry**: HTTP latency middleware exposes `X-Process-Time-Ms` on every response and reports p50/p95 latencies plus index counts at `GET /api/metrics`.

## Repository Layout

```text
.
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── tests/test_vobe.py
│   └── vobe/
│       ├── api/        # FastAPI routes and schemas
│       ├── chat/       # Stateful screening agent and memory tools
│       ├── db/         # SQLAlchemy ORM models and pgvector session
│       ├── evals/      # Synthetic dataset and eval benchmark runner
│       ├── ingest/     # GitHub REST/GraphQL and social metadata collectors
│       ├── intro/      # Double opt-in state machine and webhook verifiers
│       ├── llm/        # Gemini, OpenAI-compatible, and deterministic mock client
│       ├── profile/    # Builder DNA profiler and embedding builder
│       └── rank/       # Two-sided pgvector ranker and citation verifier
├── frontend/
│   ├── Dockerfile
│   └── src/
│       ├── app/        # Matches (/), Onboard, Screen, Intros, Evals
│       ├── components/ # Shell and active builder context
│       └── lib/api.ts  # Typed backend client
└── scripts/
    └── seed_builders.py
```

## Quickstart

### 1. Configure Environment

Copy `.env.example` to `.env` and add optional keys if you want live LLM inference and higher GitHub rate limits:

```bash
cp .env.example .env
```

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `auto` | `auto`, `gemini`, `openai`, or `mock` |
| `GEMINI_API_KEY` | empty | Enables `gemini-2.5-flash` + `text-embedding-004` (768 dims) |
| `OPENAI_API_KEY` | empty | Enables OpenAI-compatible structured outputs and embeddings |
| `GITHUB_TOKEN` | empty | Raises GitHub REST limit to 5,000 req/hr and enables GraphQL v4 |
| `STRIPE_WEBHOOK_SECRET` | dev secret | HMAC-SHA256 secret for `Stripe-Signature` verification |
| `RAZORPAY_WEBHOOK_SECRET` | dev secret | HMAC-SHA256 secret for `X-Razorpay-Signature` verification |

When neither `GEMINI_API_KEY` nor `OPENAI_API_KEY` is provided, `LLM_PROVIDER=auto` uses `mock:deterministic-v1`, allowing the entire application, seed script, and `/evals` suite to run with zero external keys.

### 2. Start the Stack

```bash
docker compose up --build
```

Services started:
- PostgreSQL 16 + `pgvector`: `localhost:5432`
- FastAPI backend: `http://localhost:8000` (`GET /health`)
- Next.js frontend: `http://localhost:3000`

### 3. Seed 18 Public Tech Builders

In a second terminal:

```bash
docker compose exec backend python /app/scripts/seed_builders.py
```

This ingests 18 public GitHub builders across infra, frontend/design, devtools, AI systems, and product/growth archetypes (falling back cleanly to bundled snapshots if unauthenticated GitHub rate limits are reached) and records an initial benchmark run.

## API Overview

- `POST /api/builders/ingest`: Ingest a GitHub handle and optional social URLs + dealbreakers.
- `POST /api/builders/ingest/batch`: Concurrently ingest up to 25 GitHub handles with bounded concurrency.
- `GET /api/builders` & `GET /api/builders/{id}`: List builders and inspect repos, signals, and active memories.
- `PATCH /api/builders/{id}/dealbreakers`: Update commitment, timezone overlap, equity split, or target role.
- `GET /api/matches/{id}` & `POST /api/matches/{id}/refresh`: Retrieve or recompute two-sided complementary matches with 5-factor `score_breakdown`.
- `GET /api/chat/{id}/history` & `POST /api/chat/{id}`: Screening conversation with persisted Postgres memory and live re-ranking.
- `DELETE /api/memories/{memory_id}`: Deactivate a memory and recompute `complement_embedding`.
- `POST /api/intros`, `POST /api/intros/{id}/respond`, `POST /api/intros/{id}/simulate-payment`: Manage double opt-in intros and test signed unlock payloads.
- `POST /api/webhooks/stripe` & `POST /api/webhooks/razorpay`: Verified payment webhook endpoints (`Stripe-Signature` / `X-Razorpay-Signature`).
- `GET /api/evals`, `POST /api/evals/run`, & `GET /api/metrics`: Inspect and run the evaluation benchmark suite plus live system telemetry.

## Eval Metrics and Verification

Run unit tests and the standalone eval benchmark locally:

```bash
PYTHONPATH=backend pytest -v backend/tests/test_vobe.py
PYTHONPATH=backend python3 -m vobe.evals.runner
```

Observed output on `mock:deterministic-v1` across the 14-profile benchmark suite (7/7 cases passed, `7 passed` in `pytest`):

| Metric | Observed Result | Description |
| :--- | :--- | :--- |
| `Precision@3` | `100.00%` | Share of top-3 matches belonging to complementary high-signal archetypes |
| `NDCG@3` | `1.0000` | Normalized discounted cumulative gain at top-3 |
| `MRR` | `1.0000` | Mean reciprocal rank of the first valid complementary partner |
| `Citation Grounding` | `100.00%` | Evidence references verified against real ingested repos and signals |
| `Hallucination Rate` | `0.00%` | Fabricated repository or metric citations (adversarial probe caught `nonexistent-hyper-kernel`) |
| `Dealbreaker Compliance` | `100.00%` | Candidates satisfying commitment, timezone, equity, and red-line filters |
| `Memory Re-Rank Lift` | `+3.1557` | Target rank improvement (`#4 -> #1`, score `0.589 -> 0.744`) after adding a screening preference |

## Backend Tests

```bash
cd backend && pytest
```

When no API keys are configured, `Settings` automatically resolves `llm_provider` to `mock` for deterministic local runs.
