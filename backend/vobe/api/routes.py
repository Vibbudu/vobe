from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from vobe.api.schemas import (
    BatchIngestRequest,
    BuilderDetailOut,
    BuilderSummaryOut,
    ChatTurnRequest,
    CreateIntroRequest,
    IngestBuilderRequest,
    MemoryOut,
    RepoOut,
    RespondIntroRequest,
    SimulatePaymentRequest,
    UpdateDealbreakersRequest,
)
from vobe.chat.agent import ScreeningAgent
from vobe.config import get_settings
from vobe.db.models import Builder, BuilderMemory, BuilderRepo, EvalRun, MatchRecord
from vobe.db.session import get_db
from vobe.evals.runner import run_eval_suite
from vobe.ingest.pipeline import batch_ingest_usernames, ingest_builder_signals
from vobe.intro.service import (
    create_intro_request,
    list_intros_for_builder,
    respond_intro_request,
    sign_razorpay_payload,
    sign_stripe_payload,
    unlock_intro_from_payment,
    verify_razorpay_signature,
    verify_stripe_signature,
)
from vobe.profile.dna import DealbreakerInput, refresh_complement_embedding, upsert_ingested_builder
from vobe.rank.engine import EvidenceBullet, RankedCandidate, rank_matches_for_builder
from vobe.telemetry import get_latency_stats

router = APIRouter(prefix="/api")


def _serialize_summary(b: Builder) -> BuilderSummaryOut:
    return BuilderSummaryOut(
        id=b.id,
        github_username=b.github_username,
        display_name=b.display_name,
        avatar_url=b.avatar_url,
        location=b.location,
        timezone_offset=b.timezone_offset,
        max_tz_diff_hours=b.max_tz_diff_hours,
        remote_ok=b.remote_ok,
        commitment_level=b.commitment_level,
        role_seeking=b.role_seeking,
        equity_expectation=b.equity_expectation,
        archetype=b.archetype,
        execution_score=b.execution_score,
        peak_coding_hours=b.peak_coding_hours,
        primary_stack=list(b.primary_stack or []),
        domain_obsessions=list(b.domain_obsessions or []),
    )


def _serialize_detail(b: Builder) -> BuilderDetailOut:
    sorted_repos = sorted(b.repos or [], key=lambda r: (r.stars, r.commits_90d), reverse=True)
    active_mems = [m for m in (b.memories or []) if m.active]
    return BuilderDetailOut(
        **_serialize_summary(b).model_dump(),
        bio=b.bio,
        x_handle=b.x_handle,
        portfolio_url=b.portfolio_url,
        indiehackers_url=b.indiehackers_url,
        producthunt_url=b.producthunt_url,
        raw_signals=b.raw_signals or {},
        builder_dna=b.builder_dna or {},
        repos=[
            RepoOut(
                id=r.id,
                name=r.name,
                full_name=r.full_name,
                description=r.description,
                language=r.language,
                stars=r.stars,
                forks=r.forks,
                is_fork=r.is_fork,
                commits_90d=r.commits_90d,
                readme_score=r.readme_score,
                html_url=r.html_url,
            )
            for r in sorted_repos
        ],
        memories=[
            MemoryOut(
                id=m.id,
                category=m.category,
                content=m.content,
                tags=list(m.tags or []),
                created_at=m.created_at,
            )
            for m in active_mems
        ],
        created_at=b.created_at,
        updated_at=b.updated_at,
    )


@router.post("/builders/ingest", response_model=BuilderDetailOut)
async def ingest_builder(
    payload: IngestBuilderRequest,
    db: AsyncSession = Depends(get_db),
) -> BuilderDetailOut:
    try:
        signals = await ingest_builder_signals(
            github_username=payload.github_username,
            x_handle=payload.x_handle,
            portfolio_url=payload.portfolio_url,
            indiehackers_url=payload.indiehackers_url,
            producthunt_url=payload.producthunt_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    dealbreakers = DealbreakerInput(
        location=payload.location,
        timezone_offset=payload.timezone_offset,
        max_tz_diff_hours=payload.max_tz_diff_hours,
        remote_ok=payload.remote_ok,
        commitment_level=payload.commitment_level,
        role_seeking=payload.role_seeking,
        equity_expectation=payload.equity_expectation,
    )
    builder = await upsert_ingested_builder(db, signals, dealbreakers)
    return _serialize_detail(builder)


@router.post("/builders/ingest/batch")
async def batch_ingest_builders(
    payload: BatchIngestRequest,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    batch_res = await batch_ingest_usernames(payload.usernames, concurrency=4)
    dealbreakers = DealbreakerInput(
        timezone_offset=payload.timezone_offset,
        max_tz_diff_hours=payload.max_tz_diff_hours,
        remote_ok=payload.remote_ok,
        commitment_level=payload.commitment_level,
        equity_expectation=payload.equity_expectation,
    )
    ingested: List[BuilderSummaryOut] = []
    for signals in batch_res["succeeded"]:
        builder = await upsert_ingested_builder(db, signals, dealbreakers)
        ingested.append(_serialize_summary(builder))
    return {
        "ingested_count": len(ingested),
        "ingested": [b.model_dump() for b in ingested],
        "failed": batch_res["failed"],
    }


@router.get("/builders", response_model=List[BuilderSummaryOut])
async def list_builders(db: AsyncSession = Depends(get_db)) -> List[BuilderSummaryOut]:
    rows = (
        await db.execute(select(Builder).order_by(Builder.execution_score.desc()))
    ).scalars().all()
    return [_serialize_summary(b) for b in rows]


@router.get("/builders/{builder_id}", response_model=BuilderDetailOut)
async def get_builder(
    builder_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> BuilderDetailOut:
    builder = (
        await db.execute(
            select(Builder)
            .options(selectinload(Builder.repos), selectinload(Builder.memories))
            .where(Builder.id == builder_id)
        )
    ).scalar_one_or_none()
    if builder is None:
        raise HTTPException(status_code=404, detail="Builder not found")
    return _serialize_detail(builder)


@router.patch("/builders/{builder_id}/dealbreakers", response_model=BuilderDetailOut)
async def update_builder_dealbreakers(
    builder_id: UUID,
    payload: UpdateDealbreakersRequest,
    db: AsyncSession = Depends(get_db),
) -> BuilderDetailOut:
    builder = (
        await db.execute(
            select(Builder)
            .options(selectinload(Builder.repos), selectinload(Builder.memories))
            .where(Builder.id == builder_id)
        )
    ).scalar_one_or_none()
    if builder is None:
        raise HTTPException(status_code=404, detail="Builder not found")

    if payload.location is not None:
        builder.location = payload.location.strip()
    if payload.timezone_offset is not None:
        builder.timezone_offset = payload.timezone_offset
    if payload.max_tz_diff_hours is not None:
        builder.max_tz_diff_hours = payload.max_tz_diff_hours
    if payload.remote_ok is not None:
        builder.remote_ok = payload.remote_ok
    if payload.commitment_level is not None:
        builder.commitment_level = payload.commitment_level
    if payload.equity_expectation is not None:
        builder.equity_expectation = payload.equity_expectation
    if payload.role_seeking is not None:
        builder.role_seeking = payload.role_seeking
        await refresh_complement_embedding(db, builder)

    await db.commit()
    await db.refresh(builder)
    return _serialize_detail(builder)


@router.get("/matches/{builder_id}", response_model=List[RankedCandidate])
async def get_matches(
    builder_id: UUID,
    limit: int = Query(default=8, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
) -> List[RankedCandidate]:
    cached = (
        await db.execute(
            select(MatchRecord)
            .where(MatchRecord.source_builder_id == builder_id)
            .order_by(MatchRecord.total_score.desc())
            .limit(limit)
        )
    ).scalars().all()

    if not cached:
        try:
            return await rank_matches_for_builder(db, builder_id, limit=limit, persist=True)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    target_ids = [m.target_builder_id for m in cached]
    targets = (
        await db.execute(
            select(Builder)
            .options(selectinload(Builder.repos))
            .where(Builder.id.in_(target_ids))
        )
    ).scalars().all()
    t_map = {t.id: t for t in targets}

    out: List[RankedCandidate] = []
    for rec in cached:
        t = t_map.get(rec.target_builder_id)
        if t is None:
            continue
        sorted_repos = sorted(t.repos or [], key=lambda r: (r.stars, r.commits_90d), reverse=True)
        out.append(
            RankedCandidate(
                target_builder_id=t.id,
                github_username=t.github_username,
                display_name=t.display_name,
                avatar_url=t.avatar_url,
                location=t.location,
                timezone_offset=t.timezone_offset,
                commitment_level=t.commitment_level,
                equity_expectation=t.equity_expectation,
                archetype=t.archetype,
                execution_score=t.execution_score,
                peak_coding_hours=t.peak_coding_hours,
                primary_stack=list(t.primary_stack or []),
                domain_obsessions=list(t.domain_obsessions or []),
                total_score=rec.total_score,
                complementarity_score=rec.complementarity_score,
                score_breakdown=rec.score_breakdown or {},
                why_you_fit=[EvidenceBullet.model_validate(b) for b in rec.why_you_fit],
                why_they_might_join=[
                    EvidenceBullet.model_validate(b) for b in rec.why_they_might_join
                ],
                cited_repos=list(rec.cited_repos or []),
                grounding_verified=rec.grounding_verified,
                summary=f"{t.archetype} match grounded on {', '.join(rec.cited_repos or ['public profile'])}.",
                top_repos=[
                    {
                        "name": r.name,
                        "full_name": r.full_name,
                        "description": r.description,
                        "language": r.language,
                        "stars": r.stars,
                        "commits_90d": r.commits_90d,
                        "readme_score": r.readme_score,
                        "html_url": r.html_url,
                    }
                    for r in sorted_repos[:3]
                ],
            )
        )
    return out


@router.post("/matches/{builder_id}/refresh", response_model=List[RankedCandidate])
async def refresh_matches(
    builder_id: UUID,
    limit: int = Query(default=8, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
) -> List[RankedCandidate]:
    try:
        return await rank_matches_for_builder(db, builder_id, limit=limit, persist=True)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/chat/{builder_id}/history")
async def get_chat_history(
    builder_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    builder = (
        await db.execute(select(Builder).where(Builder.id == builder_id))
    ).scalar_one_or_none()
    if builder is None:
        raise HTTPException(status_code=404, detail="Builder not found")
    agent = ScreeningAgent()
    return await agent.get_history(db, builder_id)


@router.post("/chat/{builder_id}")
async def send_chat_message(
    builder_id: UUID,
    payload: ChatTurnRequest,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    agent = ScreeningAgent()
    try:
        return await agent.handle_turn(db, builder_id, payload.message)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/memories/{memory_id}")
async def delete_memory(
    memory_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    mem = (
        await db.execute(select(BuilderMemory).where(BuilderMemory.id == memory_id))
    ).scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    mem.active = False
    await db.flush()
    builder = (
        await db.execute(select(Builder).where(Builder.id == mem.builder_id))
    ).scalar_one_or_none()
    if builder is not None:
        await refresh_complement_embedding(db, builder)
    await db.commit()
    return {"deleted": True, "memory_id": str(memory_id)}


@router.post("/intros")
async def request_intro(
    payload: CreateIntroRequest,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    try:
        intro = await create_intro_request(
            db,
            requester_id=payload.requester_id,
            target_id=payload.target_id,
            note=payload.note,
        )
        return {
            "id": intro.id,
            "requester_id": intro.requester_id,
            "target_id": intro.target_id,
            "status": intro.status,
            "note": intro.note,
            "created_at": intro.created_at,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/intros/{builder_id}")
async def get_intros(
    builder_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> List[Dict[str, Any]]:
    return await list_intros_for_builder(db, builder_id)


@router.post("/intros/{intro_id}/respond")
async def respond_intro(
    intro_id: UUID,
    payload: RespondIntroRequest,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    try:
        intro = await respond_intro_request(db, intro_id, accept=payload.accept)
        return {"id": intro.id, "status": intro.status}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/intros/{intro_id}/simulate-payment")
async def simulate_intro_payment(
    intro_id: UUID,
    payload: SimulatePaymentRequest,
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    settings = get_settings()
    provider = payload.provider.lower().strip()
    if provider not in ("stripe", "razorpay"):
        raise HTTPException(status_code=400, detail="Provider must be stripe or razorpay")

    if provider == "stripe":
        body = json.dumps(
            {
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": f"cs_test_{uuid.uuid4().hex[:12]}",
                        "amount_total": 1500,
                        "currency": "usd",
                        "metadata": {"intro_id": str(intro_id)},
                    }
                },
            }
        ).encode("utf-8")
        sig = sign_stripe_payload(body, settings.stripe_webhook_secret)
        if not verify_stripe_signature(body, sig, settings.stripe_webhook_secret):
            raise HTTPException(status_code=400, detail="Signature verification failed")
        parsed = json.loads(body)
        obj = parsed["data"]["object"]
        intro = await unlock_intro_from_payment(
            db,
            intro_id=intro_id,
            provider="stripe",
            payment_ref=obj["id"],
            amount_minor=obj["amount_total"],
            currency=obj["currency"],
        )
    else:
        body = json.dumps(
            {
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": f"pay_{uuid.uuid4().hex[:12]}",
                            "amount": 49900,
                            "currency": "INR",
                            "notes": {"intro_id": str(intro_id)},
                        }
                    }
                },
            }
        ).encode("utf-8")
        sig = sign_razorpay_payload(body, settings.razorpay_webhook_secret)
        if not verify_razorpay_signature(body, sig, settings.razorpay_webhook_secret):
            raise HTTPException(status_code=400, detail="Signature verification failed")
        parsed = json.loads(body)
        entity = parsed["payload"]["payment"]["entity"]
        intro = await unlock_intro_from_payment(
            db,
            intro_id=intro_id,
            provider="razorpay",
            payment_ref=entity["id"],
            amount_minor=entity["amount"],
            currency=entity["currency"],
        )

    return {
        "id": intro.id,
        "status": intro.status,
        "payment_provider": intro.payment_provider,
        "amount_minor": intro.amount_minor,
        "currency": intro.currency,
        "payment_ref": intro.payment_ref,
        "intro_payload": intro.intro_payload,
        "unlocked_at": intro.unlocked_at,
    }


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(default="", alias="Stripe-Signature"),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    settings = get_settings()
    raw_body = await request.body()
    if not verify_stripe_signature(raw_body, stripe_signature, settings.stripe_webhook_secret):
        raise HTTPException(status_code=400, detail="Invalid Stripe-Signature")

    event = json.loads(raw_body.decode("utf-8"))
    obj = (event.get("data") or {}).get("object") or {}
    metadata = obj.get("metadata") or {}
    intro_id_raw = metadata.get("intro_id")
    if not intro_id_raw:
        raise HTTPException(status_code=400, detail="Missing metadata.intro_id")

    try:
        intro = await unlock_intro_from_payment(
            db,
            intro_id=UUID(intro_id_raw),
            provider="stripe",
            payment_ref=str(obj.get("id") or "stripe_evt"),
            amount_minor=int(obj.get("amount_total") or 1500),
            currency=str(obj.get("currency") or "USD"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"received": True, "intro_id": str(intro.id), "status": intro.status}


@router.post("/webhooks/razorpay")
async def razorpay_webhook(
    request: Request,
    razorpay_signature: str = Header(default="", alias="X-Razorpay-Signature"),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    settings = get_settings()
    raw_body = await request.body()
    if not verify_razorpay_signature(raw_body, razorpay_signature, settings.razorpay_webhook_secret):
        raise HTTPException(status_code=400, detail="Invalid X-Razorpay-Signature")

    event = json.loads(raw_body.decode("utf-8"))
    entity = ((event.get("payload") or {}).get("payment") or {}).get("entity") or {}
    notes = entity.get("notes") or {}
    intro_id_raw = notes.get("intro_id")
    if not intro_id_raw:
        raise HTTPException(status_code=400, detail="Missing notes.intro_id")

    try:
        intro = await unlock_intro_from_payment(
            db,
            intro_id=UUID(intro_id_raw),
            provider="razorpay",
            payment_ref=str(entity.get("id") or "razorpay_evt"),
            amount_minor=int(entity.get("amount") or 49900),
            currency=str(entity.get("currency") or "INR"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"received": True, "intro_id": str(intro.id), "status": intro.status}


@router.get("/evals")
async def list_eval_runs(db: AsyncSession = Depends(get_db)) -> List[Dict[str, Any]]:
    rows = (
        await db.execute(select(EvalRun).order_by(EvalRun.created_at.desc()).limit(20))
    ).scalars().all()
    return [
        {
            "id": r.id,
            "model_name": r.model_name,
            "total_cases": r.total_cases,
            "precision_at_3": r.precision_at_3,
            "ndcg_at_3": r.ndcg_at_3,
            "mrr": r.mrr,
            "hallucination_rate": r.hallucination_rate,
            "citation_grounding_rate": r.citation_grounding_rate,
            "dealbreaker_compliance": r.dealbreaker_compliance,
            "memory_rerank_lift": r.memory_rerank_lift,
            "results": r.results,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/evals/run")
async def trigger_eval_run(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    report = await run_eval_suite(session=db)
    return report.model_dump()


@router.get("/metrics")
async def get_system_metrics(db: AsyncSession = Depends(get_db)) -> Dict[str, Any]:
    builders_count = int((await db.execute(select(func.count(Builder.id)))).scalar() or 0)
    repos_count = int((await db.execute(select(func.count(BuilderRepo.id)))).scalar() or 0)
    memories_count = int(
        (
            await db.execute(
                select(func.count(BuilderMemory.id)).where(BuilderMemory.active.is_(True))
            )
        ).scalar()
        or 0
    )
    matches_count = int((await db.execute(select(func.count(MatchRecord.id)))).scalar() or 0)
    verified_matches = int(
        (
            await db.execute(
                select(func.count(MatchRecord.id)).where(MatchRecord.grounding_verified.is_(True))
            )
        ).scalar()
        or 0
    )
    latest_eval = (
        await db.execute(select(EvalRun).order_by(EvalRun.created_at.desc()).limit(1))
    ).scalar_one_or_none()

    return {
        "builders_indexed": builders_count,
        "repos_indexed": repos_count,
        "active_memories": memories_count,
        "matches_cached": matches_count,
        "grounding_verified_rate": round(verified_matches / matches_count, 4)
        if matches_count > 0
        else 1.0,
        "latest_eval": (
            {
                "model_name": latest_eval.model_name,
                "precision_at_3": latest_eval.precision_at_3,
                "ndcg_at_3": latest_eval.ndcg_at_3,
                "mrr": latest_eval.mrr,
                "hallucination_rate": latest_eval.hallucination_rate,
            }
            if latest_eval is not None
            else None
        ),
        "latency_ms": get_latency_stats(),
    }
