"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Play } from "lucide-react";
import { EvalRunItem, SystemMetrics, vobeApi } from "@/lib/api";

export default function EvalsPage() {
  const [runs, setRuns] = useState<EvalRunItem[]>([]);
  const [metrics, setMetrics] = useState<SystemMetrics | null>(null);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, sysMetrics] = await Promise.all([
        vobeApi.listEvals(),
        vobeApi.getMetrics().catch(() => null),
      ]);
      setRuns(data);
      setMetrics(sysMetrics);
      setSelectedIdx(0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load eval runs");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  const handleRunBenchmark = async () => {
    setRunning(true);
    setError(null);
    try {
      await vobeApi.runEvals();
      await loadRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark run failed");
    } finally {
      setRunning(false);
    }
  };

  const activeRun = runs[selectedIdx] || null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-hairline pb-4">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">LLM Eval & Observability Suite</h1>
          <p className="mt-1 text-xs text-muted">
            Benchmarks complementary retrieval Precision@3, citation grounding against ingested
            GitHub repositories, SQL dealbreaker compliance, and memory re-ranking lift.
          </p>
        </div>

        <button
          type="button"
          onClick={handleRunBenchmark}
          disabled={running}
          className="inline-flex h-9 items-center gap-1.5 border border-ink bg-ink px-4 text-xs font-medium text-surface hover:opacity-90 disabled:opacity-50"
        >
          <Play className="h-3 w-3" />
          {running ? "Running Benchmark..." : "Run Benchmark"}
        </button>
      </div>

      {error && (
        <div className="border border-ink bg-subtle px-3 py-2 font-mono text-xs text-ink">
          Error: {error}
        </div>
      )}

      {loading && runs.length === 0 ? (
        <div className="border border-hairline bg-surface p-8 text-center font-mono text-xs text-muted">
          Loading eval benchmark runs...
        </div>
      ) : !activeRun ? (
        <div className="border border-hairline bg-surface p-8 text-center text-xs text-muted">
          No benchmark runs recorded yet. Click Run Benchmark above to execute the synthetic test
          suite.
        </div>
      ) : (
        <>
          <section className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
            <div className="border border-hairline bg-surface p-3.5">
              <div className="font-mono text-[10px] uppercase text-muted">Hallucination</div>
              <div className="mono-metric mt-1 text-xl font-semibold">
                {(activeRun.hallucination_rate * 100).toFixed(1)}%
              </div>
              <div className="mt-1 font-mono text-[10px] text-muted">target 0.0%</div>
            </div>

            <div className="border border-hairline bg-surface p-3.5">
              <div className="font-mono text-[10px] uppercase text-muted">Grounding</div>
              <div className="mono-metric mt-1 text-xl font-semibold">
                {(activeRun.citation_grounding_rate * 100).toFixed(1)}%
              </div>
              <div className="mt-1 font-mono text-[10px] text-muted">repo-verified</div>
            </div>

            <div className="border border-hairline bg-surface p-3.5">
              <div className="font-mono text-[10px] uppercase text-muted">Precision@3</div>
              <div className="mono-metric mt-1 text-xl font-semibold">
                {(activeRun.precision_at_3 * 100).toFixed(1)}%
              </div>
              <div className="mt-1 font-mono text-[10px] text-muted">complementary fit</div>
            </div>

            <div className="border border-hairline bg-surface p-3.5">
              <div className="font-mono text-[10px] uppercase text-muted">NDCG@3</div>
              <div className="mono-metric mt-1 text-xl font-semibold">
                {(activeRun.ndcg_at_3 ?? 0).toFixed(3)}
              </div>
              <div className="mt-1 font-mono text-[10px] text-muted">rank quality</div>
            </div>

            <div className="border border-hairline bg-surface p-3.5">
              <div className="font-mono text-[10px] uppercase text-muted">MRR</div>
              <div className="mono-metric mt-1 text-xl font-semibold">
                {(activeRun.mrr ?? 0).toFixed(3)}
              </div>
              <div className="mt-1 font-mono text-[10px] text-muted">first hit rank</div>
            </div>

            <div className="border border-hairline bg-surface p-3.5">
              <div className="font-mono text-[10px] uppercase text-muted">Dealbreakers</div>
              <div className="mono-metric mt-1 text-xl font-semibold">
                {(activeRun.dealbreaker_compliance * 100).toFixed(1)}%
              </div>
              <div className="mt-1 font-mono text-[10px] text-muted">SQL + red lines</div>
            </div>

            <div className="border border-hairline bg-surface p-3.5">
              <div className="font-mono text-[10px] uppercase text-muted">Memory Lift</div>
              <div className="mono-metric mt-1 text-xl font-semibold">
                +{activeRun.memory_rerank_lift.toFixed(3)}
              </div>
              <div className="mt-1 font-mono text-[10px] text-muted">rerank delta</div>
            </div>
          </section>

          {metrics && (
            <section className="flex flex-wrap items-center justify-between gap-4 border border-hairline bg-surface px-4 py-2.5 font-mono text-[11px] text-muted">
              <span>builders: {metrics.builders_indexed}</span>
              <span>repos: {metrics.repos_indexed}</span>
              <span>memories: {metrics.active_memories}</span>
              <span>cached matches: {metrics.matches_cached}</span>
              <span>
                api latency p50/p95: {metrics.latency_ms.p50.toFixed(1)}ms /{" "}
                {metrics.latency_ms.p95.toFixed(1)}ms
              </span>
            </section>
          )}

          <div className="grid gap-5 lg:grid-cols-12">
            <div className="border border-hairline bg-surface lg:col-span-4">
              <div className="border-b border-hairline px-4 py-2.5 font-mono text-[11px] uppercase tracking-wider text-muted">
                Recorded Runs ({runs.length})
              </div>
              <div className="divide-y divide-hairline">
                {runs.map((run, idx) => (
                  <button
                    key={run.id || idx}
                    type="button"
                    onClick={() => setSelectedIdx(idx)}
                    className={`w-full px-4 py-3 text-left transition-colors ${
                      idx === selectedIdx ? "bg-subtle" : "hover:bg-canvas"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-xs font-medium text-ink">
                        {run.model_name}
                      </span>
                      <span className="mono-metric text-[11px] text-muted">
                        P@3 {(run.precision_at_3 * 100).toFixed(0)}%
                      </span>
                    </div>
                    <div className="mt-1 font-mono text-[10px] text-muted">
                      {run.total_cases} cases | hallucination{" "}
                      {(run.hallucination_rate * 100).toFixed(0)}%
                    </div>
                  </button>
                ))}
              </div>
            </div>

            <div className="border border-hairline bg-surface lg:col-span-8">
              <div className="flex items-center justify-between border-b border-hairline px-4 py-2.5">
                <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
                  Case Breakdown ({activeRun.model_name})
                </span>
                <span className="font-mono text-[11px] text-muted">
                  {activeRun.results.filter((r) => r.passed).length}/{activeRun.total_cases} passed
                </span>
              </div>

              <div className="divide-y divide-hairline">
                {activeRun.results.map((item) => (
                  <div key={item.case_id} className="flex items-start justify-between gap-4 p-4">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-ink">
                          {item.case_id}
                        </span>
                        <span className="border border-hairline px-1.5 py-0.5 font-mono text-[10px] text-muted">
                          {item.category}
                        </span>
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-muted">{item.detail}</p>
                    </div>
                    <span
                      className={`shrink-0 border px-2 py-0.5 font-mono text-[10px] font-medium ${
                        item.passed
                          ? "border-ink bg-subtle text-ink"
                          : "border-ink bg-ink text-surface"
                      }`}
                    >
                      {item.passed ? "PASS" : "FAIL"}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
