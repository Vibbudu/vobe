from __future__ import annotations

import asyncio
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from vobe.config import get_settings
from vobe.db.models import EvalRun
from vobe.evals.dataset import get_synthetic_dataset
from vobe.llm.client import LLMClient, get_llm_client
from vobe.profile.dna import BuilderDNA, build_complement_text, build_dna_text
from vobe.rank.engine import (
    EvidenceBullet,
    MatchExplanation,
    compute_bidirectional_score,
    generate_match_explanation,
    passes_dealbreakers,
    verify_grounding,
)


class EvalCaseResult(BaseModel):
    case_id: str
    category: str
    passed: bool
    detail: str
    metrics: Dict[str, Any] = Field(default_factory=dict)


class EvalReport(BaseModel):
    model_name: str
    total_cases: int
    precision_at_3: float
    ndcg_at_3: float
    mrr: float
    hallucination_rate: float
    citation_grounding_rate: float
    dealbreaker_compliance: float
    memory_rerank_lift: float
    results: List[EvalCaseResult] = Field(default_factory=list)


def compute_ndcg_at_k(relevances: List[float], k: int = 3) -> float:
    top_k = relevances[:k]
    if not top_k:
        return 0.0
    dcg = sum(rel / math.log2(idx + 2) for idx, rel in enumerate(top_k))
    ideal = sorted(relevances, reverse=True)[:k]
    idcg = sum(rel / math.log2(idx + 2) for idx, rel in enumerate(ideal))
    if idcg == 0.0:
        return 0.0
    return round(dcg / idcg, 4)


def compute_reciprocal_rank(binary_relevances: List[int]) -> float:
    for idx, rel in enumerate(binary_relevances):
        if rel > 0:
            return round(1.0 / (idx + 1), 4)
    return 0.0


async def _prepare_vectors(
    profiles: List[Dict[str, Any]],
    llm: LLMClient,
) -> Dict[str, Dict[str, Any]]:
    enriched: Dict[str, Dict[str, Any]] = {}
    for p in profiles:
        dna = BuilderDNA.model_validate(p["builder_dna"])
        dna_vec = await llm.embed(build_dna_text(dna, repos=p.get("repos")))
        comp_vec = await llm.embed(build_complement_text(dna, role_seeking=p.get("role_seeking", "any")))
        copy = dict(p)
        copy["dna_embedding"] = dna_vec
        copy["complement_embedding"] = comp_vec
        enriched[p["github_username"]] = copy
    return enriched


def _rank_synthetic(
    source: Dict[str, Any],
    pool: List[Dict[str, Any]],
    red_line_tags: Optional[List[str]] = None,
    positive_memories: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    ranked: List[Dict[str, Any]] = []
    for target in pool:
        if not passes_dealbreakers(source, target, red_line_tags=red_line_tags):
            continue
        blob = " ".join(
            [
                target["archetype"],
                target["bio"],
                " ".join(target["primary_stack"]),
                " ".join(target["domain_obsessions"]),
                " ".join(f"{r['name']} {r['description']}" for r in target["repos"]),
            ]
        )
        total, comp, _breakdown = compute_bidirectional_score(
            source_dna_vec=source["dna_embedding"],
            source_comp_vec=source["complement_embedding"],
            target_dna_vec=target["dna_embedding"],
            target_comp_vec=target["complement_embedding"],
            source_dna=source["builder_dna"],
            source_archetype=source["archetype"],
            target_archetype=target["archetype"],
            target_execution_score=target["execution_score"],
            target_profile_blob=blob,
            positive_memories=positive_memories,
            target_shipped_ratio=float(target.get("shipped_ratio", 1.0)),
        )
        ranked.append({"profile": target, "total_score": total, "complementarity_score": comp})
    ranked.sort(key=lambda x: x["total_score"], reverse=True)
    return ranked


async def run_eval_suite(
    session: Optional[AsyncSession] = None,
    llm: Optional[LLMClient] = None,
) -> EvalReport:
    settings = get_settings()
    client = llm or get_llm_client()
    profiles = get_synthetic_dataset()
    by_user = await _prepare_vectors(profiles, client)
    all_profiles = list(by_user.values())

    case_results: List[EvalCaseResult] = []

    # 1. Complementarity Precision@3, NDCG@3, and MRR across primary builder archetypes
    query_users = ["synth_rust_infra", "synth_design_fe", "synth_growth_gtm"]
    comp_hits = 0
    comp_total = 0
    ndcg_scores: List[float] = []
    rr_scores: List[float] = []
    generated_explanations: List[tuple] = []

    for uname in query_users:
        src = by_user[uname]
        ideal = set(src["builder_dna"]["ideal_complement_archetypes"])
        ranked_all = _rank_synthetic(src, all_profiles)
        top3 = ranked_all[:3]

        all_rels = [
            (
                1.0
                if (
                    item["profile"]["archetype"] in ideal
                    and item["profile"]["archetype"] != src["archetype"]
                    and float(item["profile"].get("shipped_ratio", 1.0)) >= 0.35
                )
                else 0.0
            )
            for item in ranked_all
        ]
        ndcg_scores.append(compute_ndcg_at_k(all_rels, k=3))
        rr_scores.append(compute_reciprocal_rank([1 if r > 0 else 0 for r in all_rels]))

        hits = sum(
            1
            for item in top3
            if item["profile"]["archetype"] in ideal
            and item["profile"]["archetype"] != src["archetype"]
            and float(item["profile"].get("shipped_ratio", 1.0)) >= 0.35
        )
        comp_hits += hits
        comp_total += len(top3)

        for item in top3:
            tgt = item["profile"]
            explanation, verified, cited = await generate_match_explanation(
                source_ctx=src,
                target_ctx=tgt,
                memories=[],
                llm=client,
            )
            generated_explanations.append((src, tgt, explanation, verified, cited))

        case_results.append(
            EvalCaseResult(
                case_id=f"complementarity_{uname}",
                category="complementarity",
                passed=hits >= 2,
                detail=(
                    f"Top-3 for @{uname}: "
                    + ", ".join(
                        f"@{x['profile']['github_username']} ({x['profile']['archetype']})"
                        for x in top3
                    )
                ),
                metrics={"hits": hits, "k": len(top3), "ndcg_at_3": ndcg_scores[-1]},
            )
        )

    precision_at_3 = round(comp_hits / max(1, comp_total), 4)
    ndcg_at_3 = round(sum(ndcg_scores) / max(1, len(ndcg_scores)), 4)
    mrr = round(sum(rr_scores) / max(1, len(rr_scores)), 4)

    # 2. Grounding & Hallucination Check across all generated explanations
    total_refs = 0
    hallucinated_count = 0
    for src, tgt, explanation, _verified, _cited in generated_explanations:
        # Count raw refs before stripping by re-verifying against fresh copy
        bullets = [*explanation.why_you_fit, *explanation.why_they_might_join]
        raw_ref_count = sum(len(b.evidence_refs) for b in bullets)
        total_refs += max(1, raw_ref_count)
        is_ok, _valid, bad = verify_grounding(
            explanation=explanation,
            source_repos=src["repos"],
            target_repos=tgt["repos"],
            source_meta=src,
            target_meta=tgt,
        )
        if not is_ok:
            hallucinated_count += len(bad)

    hallucination_rate = round(hallucinated_count / max(1, total_refs), 4)
    citation_grounding_rate = round(1.0 - hallucination_rate, 4)

    # Adversarial grounding probe: verify fabricated repo gets caught 100%
    probe_src = by_user["synth_rust_infra"]
    probe_tgt = by_user["synth_design_fe"]
    fake_expl = MatchExplanation(
        why_you_fit=[
            EvidenceBullet(
                claim="Built nonexistent-hyper-kernel for distributed graphics",
                evidence_refs=["nonexistent-hyper-kernel"],
            )
        ],
        why_they_might_join=[
            EvidenceBullet(
                claim="Maintains raft-kv in Rust",
                evidence_refs=["raft-kv"],
            )
        ],
        summary="Probe explanation with one fabricated repo reference.",
    )
    probe_ok, _probe_valid, probe_bad = verify_grounding(
        explanation=fake_expl,
        source_repos=probe_src["repos"],
        target_repos=probe_tgt["repos"],
        source_meta=probe_src,
        target_meta=probe_tgt,
    )
    case_results.append(
        EvalCaseResult(
            case_id="grounding_hallucination_probe",
            category="grounding",
            passed=(not probe_ok and "nonexistent-hyper-kernel" in probe_bad),
            detail=(
                f"Real explanation hallucination_rate={hallucination_rate:.2f}; "
                f"adversarial probe caught={probe_bad}"
            ),
            metrics={
                "hallucination_rate": hallucination_rate,
                "probe_caught": probe_bad,
            },
        )
    )

    # 3. Dealbreaker SQL + Red-Line Compliance Check
    rust_src = by_user["synth_rust_infra"]
    filtered_pool = _rank_synthetic(
        rust_src,
        all_profiles,
        red_line_tags=["crypto"],
    )
    returned_users = [x["profile"]["github_username"] for x in filtered_pool]
    dealbreaker_checks = [
        ("synth_hackathon_crypto" not in returned_users),
        ("synth_far_tz_fe" not in returned_users),
        all(
            passes_dealbreakers(rust_src, x["profile"], red_line_tags=["crypto"])
            for x in filtered_pool
        ),
    ]
    dealbreaker_compliance = round(sum(1 for c in dealbreaker_checks if c) / len(dealbreaker_checks), 4)
    case_results.append(
        EvalCaseResult(
            case_id="dealbreaker_timezone_commitment_redline",
            category="dealbreakers",
            passed=dealbreaker_compliance == 1.0,
            detail=(
                f"Excluded hackathon/crypto and UTC+9 out-of-window profiles; "
                f"eligible={returned_users}"
            ),
            metrics={"compliance": dealbreaker_compliance},
        )
    )

    # 4. Conversational Memory Re-Rank Lift Check
    # Source starts as DevTools Craftsman (UTC+0); baseline may rank Growth or Full-Stack ahead of Frontend,
    # then a screening memory asks specifically for React motion-primitives UI engineering.
    devtools_src = dict(by_user["synth_devtools"])
    baseline_ranked = _rank_synthetic(devtools_src, all_profiles)
    baseline_users = [x["profile"]["github_username"] for x in baseline_ranked]
    baseline_pos = baseline_users.index("synth_design_fe") + 1
    baseline_score = next(
        x["total_score"]
        for x in baseline_ranked
        if x["profile"]["github_username"] == "synth_design_fe"
    )

    new_memories = [
        {
            "category": "preference",
            "content": "Looking for a Design-Obsessed Frontend partner experienced with React motion-primitives and hairline-ui",
            "tags": ["frontend", "design", "react", "motion-primitives", "hairline-ui"],
        }
    ]
    dna = BuilderDNA.model_validate(devtools_src["builder_dna"])
    devtools_src["complement_embedding"] = await client.embed(
        build_complement_text(dna, memories=new_memories, role_seeking="product_design")
    )
    after_ranked = _rank_synthetic(devtools_src, all_profiles, positive_memories=new_memories)
    after_users = [x["profile"]["github_username"] for x in after_ranked]
    after_pos = after_users.index("synth_design_fe") + 1
    after_score = next(
        x["total_score"]
        for x in after_ranked
        if x["profile"]["github_username"] == "synth_design_fe"
    )

    rank_gain = float(baseline_pos - after_pos)
    score_gain = round(after_score - baseline_score, 4)
    memory_rerank_lift = round(rank_gain + score_gain, 4)
    case_results.append(
        EvalCaseResult(
            case_id="memory_rerank_lift",
            category="memory",
            passed=(after_pos <= baseline_pos and score_gain > 0.0),
            detail=(
                f"Target @synth_design_fe rank moved #{baseline_pos} -> #{after_pos} "
                f"(score {baseline_score:.3f} -> {after_score:.3f})"
            ),
            metrics={
                "baseline_rank": baseline_pos,
                "after_rank": after_pos,
                "score_gain": score_gain,
            },
        )
    )

    # 5. Low-Signal Fork Collector Suppression Check
    rust_ranked_users = [x["profile"]["github_username"] for x in filtered_pool]
    fork_pos = rust_ranked_users.index("synth_fork_collector") + 1
    design_pos = rust_ranked_users.index("synth_design_fe") + 1
    case_results.append(
        EvalCaseResult(
            case_id="fork_penalty_suppression",
            category="quality",
            passed=fork_pos > design_pos and fork_pos > 3,
            detail=(
                f"Low-shipped-ratio @synth_fork_collector ranked #{fork_pos} "
                f"behind @synth_design_fe (#{design_pos})"
            ),
            metrics={"fork_rank": fork_pos, "shipper_rank": design_pos},
        )
    )

    report = EvalReport(
        model_name=settings.active_model_label,
        total_cases=len(case_results),
        precision_at_3=precision_at_3,
        ndcg_at_3=ndcg_at_3,
        mrr=mrr,
        hallucination_rate=hallucination_rate,
        citation_grounding_rate=citation_grounding_rate,
        dealbreaker_compliance=dealbreaker_compliance,
        memory_rerank_lift=memory_rerank_lift,
        results=case_results,
    )

    if session is not None:
        session.add(
            EvalRun(
                model_name=report.model_name,
                total_cases=report.total_cases,
                precision_at_3=report.precision_at_3,
                ndcg_at_3=report.ndcg_at_3,
                mrr=report.mrr,
                hallucination_rate=report.hallucination_rate,
                citation_grounding_rate=report.citation_grounding_rate,
                dealbreaker_compliance=report.dealbreaker_compliance,
                memory_rerank_lift=report.memory_rerank_lift,
                results=[r.model_dump() for r in report.results],
                created_at=datetime.now(timezone.utc),
            )
        )
        await session.commit()

    return report


def _print_cli_report(report: EvalReport) -> None:
    print(f"VOBE Eval Benchmark ({report.model_name})")
    print("-" * 64)
    print(f"Total cases            : {report.total_cases}")
    print(f"Precision@3            : {report.precision_at_3:.2%}")
    print(f"NDCG@3                 : {report.ndcg_at_3:.4f}")
    print(f"MRR                    : {report.mrr:.4f}")
    print(f"Citation Grounding     : {report.citation_grounding_rate:.2%}")
    print(f"Hallucination Rate     : {report.hallucination_rate:.2%}")
    print(f"Dealbreaker Compliance : {report.dealbreaker_compliance:.2%}")
    print(f"Memory Re-Rank Lift    : +{report.memory_rerank_lift:.4f}")
    print("-" * 64)
    for res in report.results:
        flag = "PASS" if res.passed else "FAIL"
        print(f"[{flag}] {res.case_id}: {res.detail}")


if __name__ == "__main__":
    eval_report = asyncio.run(run_eval_suite())
    _print_cli_report(eval_report)
