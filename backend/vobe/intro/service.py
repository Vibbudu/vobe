from __future__ import annotations

import hashlib
import hmac
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from vobe.db.models import Builder, IntroRequest


def sign_stripe_payload(
    payload_bytes: bytes,
    secret: str,
    timestamp: Optional[int] = None,
) -> str:
    ts = int(timestamp if timestamp is not None else time.time())
    signed_payload = f"{ts}.".encode("utf-8") + payload_bytes
    sig = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def verify_stripe_signature(
    payload_bytes: bytes,
    sig_header: str,
    secret: str,
) -> bool:
    if not sig_header or not secret:
        return False
    parts: Dict[str, str] = {}
    for item in sig_header.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            parts[k.strip()] = v.strip()

    ts_str = parts.get("t")
    v1_sig = parts.get("v1")
    if not ts_str or not v1_sig:
        return False

    signed_payload = f"{ts_str}.".encode("utf-8") + payload_bytes
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, v1_sig)


def sign_razorpay_payload(payload_bytes: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()


def verify_razorpay_signature(
    payload_bytes: bytes,
    sig_header: str,
    secret: str,
) -> bool:
    if not sig_header or not secret:
        return False
    expected = sign_razorpay_payload(payload_bytes, secret)
    return hmac.compare_digest(expected, sig_header.strip())


def build_grounded_intro_payload(
    requester: Builder,
    target: Builder,
    note: str = "",
) -> Dict[str, Any]:
    req_repos = sorted(requester.repos or [], key=lambda r: r.stars, reverse=True)
    tgt_repos = sorted(target.repos or [], key=lambda r: r.stars, reverse=True)

    req_top = req_repos[0].full_name if req_repos else f"github.com/{requester.github_username}"
    tgt_top = tgt_repos[0].full_name if tgt_repos else f"github.com/{target.github_username}"

    subject = (
        f"VOBE Intro: @{requester.github_username} ({requester.archetype}) "
        f"+ @{target.github_username} ({target.archetype})"
    )
    note_line = f"\nRequester note: {note}\n" if note.strip() else ""
    body_text = (
        f"Both builders opted in on VOBE.\n\n"
        f"1. @{requester.github_username} ({requester.archetype}, execution {requester.execution_score:.0f}/100)\n"
        f"   Proof of work: {req_top} | Stack: {', '.join((requester.primary_stack or [])[:4])}\n"
        f"   GitHub: https://github.com/{requester.github_username}\n\n"
        f"2. @{target.github_username} ({target.archetype}, execution {target.execution_score:.0f}/100)\n"
        f"   Proof of work: {tgt_top} | Stack: {', '.join((target.primary_stack or [])[:4])}\n"
        f"   GitHub: https://github.com/{target.github_username}\n"
        f"{note_line}\n"
        f"Commitment: {requester.commitment_level} | Timezones: UTC{requester.timezone_offset:+d} / UTC{target.timezone_offset:+d}\n"
        f"Reply all to kick off a 20 minute build sync."
    )

    email_payload = {
        "to": f"{target.github_username}@users.noreply.github.com",
        "cc": f"{requester.github_username}@users.noreply.github.com",
        "subject": subject,
        "body_text": body_text,
    }

    whatsapp_payload = {
        "messaging_product": "whatsapp",
        "to": f"@{target.github_username}",
        "type": "template",
        "template": {
            "name": "vobe_double_opt_in_intro",
            "language": {"code": "en"},
            "components": [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": f"@{requester.github_username} ({requester.archetype})"},
                        {"type": "text", "text": req_top},
                        {"type": "text", "text": f"@{target.github_username} ({target.archetype})"},
                        {"type": "text", "text": tgt_top},
                    ],
                }
            ],
        },
    }

    return {
        "email": email_payload,
        "whatsapp": whatsapp_payload,
    }


async def create_intro_request(
    session: AsyncSession,
    requester_id: UUID,
    target_id: UUID,
    note: str = "",
) -> IntroRequest:
    if requester_id == target_id:
        raise ValueError("Cannot request an intro with yourself")

    existing = (
        await session.execute(
            select(IntroRequest).where(
                IntroRequest.requester_id == requester_id,
                IntroRequest.target_id == target_id,
                IntroRequest.status != "declined",
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    intro = IntroRequest(
        requester_id=requester_id,
        target_id=target_id,
        status="pending_target",
        note=note.strip(),
    )
    session.add(intro)
    await session.commit()
    await session.refresh(intro)
    return intro


async def respond_intro_request(
    session: AsyncSession,
    intro_id: UUID,
    accept: bool,
) -> IntroRequest:
    intro = (
        await session.execute(select(IntroRequest).where(IntroRequest.id == intro_id))
    ).scalar_one_or_none()
    if intro is None:
        raise ValueError(f"Intro request {intro_id} not found")
    if intro.status == "unlocked":
        return intro

    intro.status = "both_accepted" if accept else "declined"
    await session.commit()
    await session.refresh(intro)
    return intro


async def unlock_intro_from_payment(
    session: AsyncSession,
    intro_id: UUID,
    provider: str,
    payment_ref: str,
    amount_minor: int,
    currency: str,
) -> IntroRequest:
    intro = (
        await session.execute(select(IntroRequest).where(IntroRequest.id == intro_id))
    ).scalar_one_or_none()
    if intro is None:
        raise ValueError(f"Intro request {intro_id} not found")

    if intro.status == "unlocked":
        return intro
    if intro.status != "both_accepted":
        raise ValueError(
            f"Intro {intro_id} must be in 'both_accepted' state before payment unlock (current: {intro.status})"
        )

    requester = (
        await session.execute(
            select(Builder).options(selectinload(Builder.repos)).where(Builder.id == intro.requester_id)
        )
    ).scalar_one()
    target = (
        await session.execute(
            select(Builder).options(selectinload(Builder.repos)).where(Builder.id == intro.target_id)
        )
    ).scalar_one()

    intro.status = "unlocked"
    intro.payment_provider = provider
    intro.payment_ref = payment_ref
    intro.amount_minor = amount_minor
    intro.currency = currency.upper()
    intro.unlocked_at = datetime.now(timezone.utc)
    intro.intro_payload = build_grounded_intro_payload(requester, target, note=intro.note)

    await session.commit()
    await session.refresh(intro)
    return intro


async def list_intros_for_builder(
    session: AsyncSession, builder_id: UUID
) -> List[Dict[str, Any]]:
    rows = (
        await session.execute(
            select(IntroRequest)
            .where(
                or_(
                    IntroRequest.requester_id == builder_id,
                    IntroRequest.target_id == builder_id,
                )
            )
            .order_by(IntroRequest.created_at.desc())
        )
    ).scalars().all()

    builder_ids = set()
    for r in rows:
        builder_ids.add(r.requester_id)
        builder_ids.add(r.target_id)

    builders_map: Dict[UUID, Builder] = {}
    if builder_ids:
        b_rows = (
            await session.execute(select(Builder).where(Builder.id.in_(list(builder_ids))))
        ).scalars().all()
        builders_map = {b.id: b for b in b_rows}

    out: List[Dict[str, Any]] = []
    for r in rows:
        req_b = builders_map.get(r.requester_id)
        tgt_b = builders_map.get(r.target_id)
        out.append(
            {
                "id": r.id,
                "requester_id": r.requester_id,
                "requester_username": req_b.github_username if req_b else "",
                "requester_archetype": req_b.archetype if req_b else "",
                "target_id": r.target_id,
                "target_username": tgt_b.github_username if tgt_b else "",
                "target_archetype": tgt_b.archetype if tgt_b else "",
                "status": r.status,
                "note": r.note,
                "payment_provider": r.payment_provider,
                "amount_minor": r.amount_minor,
                "currency": r.currency,
                "payment_ref": r.payment_ref,
                "intro_payload": r.intro_payload,
                "created_at": r.created_at,
                "unlocked_at": r.unlocked_at,
            }
        )
    return out
