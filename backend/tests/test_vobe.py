from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from vobe.evals.runner import run_eval_suite
from vobe.ingest.github import (
    compute_commit_velocity,
    compute_peak_coding_hours,
    compute_readme_quality,
    compute_shipped_ratio,
)
from vobe.intro.service import (
    sign_razorpay_payload,
    sign_stripe_payload,
    verify_razorpay_signature,
    verify_stripe_signature,
)
from vobe.llm.client import LLMClient, deterministic_embed
from vobe.rank.engine import (
    EvidenceBullet,
    MatchExplanation,
    compute_bidirectional_score,
    get_archetype_synergy,
    passes_dealbreakers,
    verify_grounding,
)


def test_github_activity_metrics() -> None:
    repos = [
        {"name": "core-kv", "fork": False},
        {"name": "ui-kit", "fork": False},
        {"name": "upstream-fork", "fork": True},
    ]
    ratio = compute_shipped_ratio(repos)
    assert ratio["shipped_repos"] == 2
    assert ratio["forked_repos"] == 1
    assert ratio["shipped_ratio"] == pytest.approx(0.667, abs=0.01)

    now = datetime.now(timezone.utc)
    events = [
        {
            "type": "PushEvent",
            "created_at": now.replace(hour=21, minute=10).isoformat(),
            "repo": {"name": "u/core-kv"},
            "payload": {"size": 4},
        },
        {
            "type": "PushEvent",
            "created_at": (now - timedelta(days=2)).replace(hour=22, minute=5).isoformat(),
            "repo": {"name": "u/core-kv"},
            "payload": {"size": 3},
        },
    ]
    assert compute_peak_coding_hours(events) == "20:00-24:00 UTC (Night)"
    velocity = compute_commit_velocity(events)
    assert velocity["commits_90d"] == 7
    assert velocity["repo_commit_counts"]["core-kv"] == 7

    rich_readme = (
        "# Core KV\n\n## Install\n```bash\ncargo install core-kv\n```\n\n"
        "## Architecture\nDeterministic Raft engine with benchmarks at https://example.com\n"
        + ("details " * 200)
    )
    assert compute_readme_quality(rich_readme) >= 75.0
    assert compute_readme_quality("") == 0.0


def test_grounding_verifier_detects_hallucinations() -> None:
    src_repos = [{"name": "raft-kv", "full_name": "elena/raft-kv", "language": "Rust"}]
    tgt_repos = [{"name": "motion-kit", "full_name": "marcus/motion-kit", "language": "TypeScript"}]
    src_meta = {"github_username": "elena", "archetype": "Cracked Infra Engineer", "primary_stack": ["Rust"]}
    tgt_meta = {"github_username": "marcus", "archetype": "Design-Obsessed Frontend", "primary_stack": ["TypeScript"]}

    explanation = MatchExplanation(
        why_you_fit=[
            EvidenceBullet(
                claim="Built motion-kit and fake/hallucinated-repo for React interfaces.",
                evidence_refs=["motion-kit", "phantom-db"],
            )
        ],
        why_they_might_join=[
            EvidenceBullet(
                claim="Needs Rust core ownership shown in raft-kv.",
                evidence_refs=["raft-kv"],
            )
        ],
        summary="Test grounding.",
    )

    verified, valid_refs, hallucinated = verify_grounding(
        explanation=explanation,
        source_repos=src_repos,
        target_repos=tgt_repos,
        source_meta=src_meta,
        target_meta=tgt_meta,
    )
    assert verified is False
    assert "motion-kit" in valid_refs
    assert "raft-kv" in valid_refs
    assert "phantom-db" in hallucinated
    assert "fake/hallucinated-repo" in hallucinated
    assert "phantom-db" not in explanation.why_you_fit[0].evidence_refs


def test_dealbreaker_filters() -> None:
    source = {
        "id": "1",
        "commitment_level": "full_time",
        "equity_expectation": "equal_split",
        "timezone_offset": -8,
        "max_tz_diff_hours": 6,
        "remote_ok": True,
    }
    valid_target = {
        "id": "2",
        "commitment_level": "full_time",
        "equity_expectation": "flexible",
        "timezone_offset": -5,
        "remote_ok": True,
        "archetype": "Design-Obsessed Frontend",
        "bio": "Design engineer",
        "primary_stack": ["TypeScript"],
        "domain_obsessions": ["design-systems"],
        "repos": [],
    }
    far_tz_target = {**valid_target, "id": "3", "timezone_offset": 9}
    crypto_target = {
        **valid_target,
        "id": "4",
        "primary_stack": ["Solidity", "Crypto"],
        "domain_obsessions": ["crypto"],
    }

    assert passes_dealbreakers(source, valid_target, red_line_tags=["crypto"]) is True
    assert passes_dealbreakers(source, far_tz_target, red_line_tags=["crypto"]) is False
    assert passes_dealbreakers(source, crypto_target, red_line_tags=["crypto"]) is False


def test_stripe_and_razorpay_webhook_signatures() -> None:
    payload = json.dumps({"intro_id": "abc", "amount": 1500}).encode("utf-8")
    stripe_secret = "whsec_test_stripe"
    stripe_sig = sign_stripe_payload(payload, stripe_secret, timestamp=1700000000)
    assert verify_stripe_signature(payload, stripe_sig, stripe_secret) is True
    assert verify_stripe_signature(b'{"tampered":true}', stripe_sig, stripe_secret) is False

    rzp_secret = "whsec_test_razorpay"
    rzp_sig = sign_razorpay_payload(payload, rzp_secret)
    assert verify_razorpay_signature(payload, rzp_sig, rzp_secret) is True
    assert verify_razorpay_signature(payload, "deadbeef", rzp_secret) is False


def test_five_factor_score_breakdown_and_synergy() -> None:
    assert get_archetype_synergy("Cracked Infra Engineer", "Design-Obsessed Frontend") == 1.0
    assert get_archetype_synergy("Cracked Infra Engineer", "Cracked Infra Engineer") == 0.15

    src_dna_vec = deterministic_embed("Cracked Infra Engineer Rust distributed systems")
    src_comp_vec = deterministic_embed("Design-Obsessed Frontend TypeScript React UI")
    fe_dna_vec = deterministic_embed("Design-Obsessed Frontend TypeScript React UI")
    fe_comp_vec = deterministic_embed("Cracked Infra Engineer Rust distributed systems")

    complementary_score, _, comp_breakdown = compute_bidirectional_score(
        source_dna_vec=src_dna_vec,
        source_comp_vec=src_comp_vec,
        target_dna_vec=fe_dna_vec,
        target_comp_vec=fe_comp_vec,
        source_dna={"ideal_complement_archetypes": ["Design-Obsessed Frontend"]},
        source_archetype="Cracked Infra Engineer",
        target_archetype="Design-Obsessed Frontend",
        target_execution_score=88.0,
        target_profile_blob="TypeScript React UI",
        target_shipped_ratio=0.92,
    )
    duplicate_score, _, _ = compute_bidirectional_score(
        source_dna_vec=src_dna_vec,
        source_comp_vec=src_comp_vec,
        target_dna_vec=src_dna_vec,
        target_comp_vec=src_comp_vec,
        source_dna={"ideal_complement_archetypes": ["Design-Obsessed Frontend"]},
        source_archetype="Cracked Infra Engineer",
        target_archetype="Cracked Infra Engineer",
        target_execution_score=88.0,
        target_profile_blob="Rust distributed systems",
        target_shipped_ratio=0.92,
    )
    fork_score, _, fork_breakdown = compute_bidirectional_score(
        source_dna_vec=src_dna_vec,
        source_comp_vec=src_comp_vec,
        target_dna_vec=fe_dna_vec,
        target_comp_vec=fe_comp_vec,
        source_dna={"ideal_complement_archetypes": ["Design-Obsessed Frontend"]},
        source_archetype="Cracked Infra Engineer",
        target_archetype="Design-Obsessed Frontend",
        target_execution_score=34.0,
        target_profile_blob="TypeScript React",
        target_shipped_ratio=0.12,
    )

    assert complementary_score > duplicate_score
    assert complementary_score > fork_score
    assert comp_breakdown["archetype_synergy"] == 1.0
    assert comp_breakdown["execution_trust"] > fork_breakdown["execution_trust"]


def test_weighted_dna_classifier_avoids_false_positives() -> None:
    client = LLMClient()
    fe_payload = {
        "primary_stack": ["TypeScript", "CSS", "React"],
        "bio": "Design engineer crafting UI components with minimal database metadata.",
        "metrics": {"shipped_repos": 18, "commits_90d": 100, "total_stars": 2400, "avg_readme_score": 88, "shipped_ratio": 0.9},
        "repos": [
            {"name": "ui-motion", "description": "Accessible React animation and Tailwind primitives", "language": "TypeScript", "stars": 1900},
            {"name": "design-tokens", "description": "CSS hairline component design system", "language": "CSS", "stars": 500},
        ],
        "social": {},
    }
    dna = client._derive_mock_dna(fe_payload)
    assert dna["archetype"] == "Design-Obsessed Frontend"

    fork_payload = {
        **fe_payload,
        "metrics": {"shipped_repos": 2, "commits_90d": 6, "total_stars": 5, "avg_readme_score": 30, "shipped_ratio": 0.12},
    }
    fork_dna = client._derive_mock_dna(fork_payload)
    assert fork_dna["execution_score"] < dna["execution_score"]


@pytest.mark.asyncio
async def test_eval_suite_benchmarks() -> None:
    report = await run_eval_suite()
    assert report.total_cases >= 7
    assert report.hallucination_rate == 0.0
    assert report.citation_grounding_rate == 1.0
    assert report.dealbreaker_compliance == 1.0
    assert report.precision_at_3 >= 0.85
    assert report.ndcg_at_3 >= 0.85
    assert report.mrr >= 0.9
    assert report.memory_rerank_lift > 0.0
    assert all(case.passed for case in report.results)


def test_telemetry_latency_stats_empty_and_populated() -> None:
    from vobe.telemetry import get_latency_stats, record_latency_ms, reset_latency_stats

    reset_latency_stats()
    assert get_latency_stats() == {"p50": 0.0, "p95": 0.0, "samples": 0}
    record_latency_ms(12.345)
    record_latency_ms(40.0)
    stats = get_latency_stats()
    assert stats["samples"] == 2
    assert stats["p95"] >= stats["p50"]
    reset_latency_stats()
    assert get_latency_stats()["samples"] == 0


def test_settings_mock_fallback_without_keys() -> None:
    from vobe.config import Settings

    s = Settings(llm_provider="auto", gemini_api_key="", openai_api_key="")
    assert s.resolved_llm_provider == "mock"
    assert s.active_model_label == "mock:deterministic-v1"


def test_settings_explicit_mock_provider() -> None:
    from vobe.config import Settings

    s = Settings(llm_provider="mock", gemini_api_key="dummy")
    assert s.resolved_llm_provider == "mock"


def test_deterministic_embed_shape_and_determinism() -> None:
    vec1 = deterministic_embed("rust distributed systems")
    vec2 = deterministic_embed("rust distributed systems")
    assert vec1 == vec2
    assert len(vec1) > 0


def test_deterministic_embed_distinct_inputs() -> None:
    v_a = deterministic_embed("python fastapi backend")
    v_b = deterministic_embed("typescript react motion")
    assert v_a != v_b


def test_stripe_signature_verification() -> None:
    payload = b'{"event":"intro.paid"}'
    secret = "whsec_test_secret"
    sig = sign_stripe_payload(payload, secret)
    assert verify_stripe_signature(payload, sig, secret)
    assert not verify_stripe_signature(payload, "invalid", secret)


def test_razorpay_signature_verification() -> None:
    payload = b'{"event":"payment.captured"}'
    secret = "rzp_test_secret"
    sig = sign_razorpay_payload(payload, secret)
    assert verify_razorpay_signature(payload, sig, secret)
    assert not verify_razorpay_signature(payload, "bad_sig", secret)


def test_shipped_ratio_empty_repos() -> None:
    ratio = compute_shipped_ratio([])
    assert ratio["shipped_repos"] == 0
    assert ratio["forked_repos"] == 0
    assert ratio["shipped_ratio"] == 0.0


def test_commit_velocity_empty_events() -> None:
    velocity = compute_commit_velocity([])
    assert velocity["commits_90d"] == 0
    assert velocity["repo_commit_counts"] == {}


def test_peak_coding_hours_empty() -> None:
    result = compute_peak_coding_hours([])
    assert isinstance(result, str)


def test_archetype_synergy_bounds() -> None:
    score = get_archetype_synergy("Cracked Infra Engineer", "Design-Obsessed Frontend")
    assert 0.0 <= score <= 1.0


def test_llm_client_instantiation() -> None:
    client = LLMClient()
    assert client is not None


def test_telemetry_latency_p95_ordering() -> None:
    from vobe.telemetry import get_latency_stats, record_latency_ms, reset_latency_stats
    reset_latency_stats()
    for val in [5.0, 10.0, 20.0, 50.0, 100.0]:
        record_latency_ms(val)
    stats = get_latency_stats()
    assert stats["samples"] == 5
    assert stats["p95"] >= stats["p50"] >= 5.0
    reset_latency_stats()


def test_readme_quality_minimal() -> None:
    score = compute_readme_quality("# Project\nShort note.")
    assert 0.0 <= score <= 100.0
