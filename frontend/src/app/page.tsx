"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, CheckCircle2, AlertTriangle, ArrowUpRight } from "lucide-react";
import { RankedMatch, vobeApi } from "@/lib/api";
import { useActiveBuilder } from "@/components/BuilderContext";

export default function MatchesPage() {
  const { activeBuilder, activeId, reloadBuilders, loading: buildersLoading } = useActiveBuilder();
  const [matches, setMatches] = useState<RankedMatch[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [commitment, setCommitment] = useState("full_time");
  const [maxTzDiff, setMaxTzDiff] = useState("8");
  const [equity, setEquity] = useState("equal_split");
  const [savingFilters, setSavingFilters] = useState(false);

  const [introNotes, setIntroNotes] = useState<Record<string, string>>({});
  const [introSent, setIntroSent] = useState<Record<string, string>>({});

  useEffect(() => {
    if (activeBuilder) {
      setCommitment(activeBuilder.commitment_level);
      setMaxTzDiff(String(activeBuilder.max_tz_diff_hours));
      setEquity(activeBuilder.equity_expectation);
    }
  }, [activeBuilder]);

  const loadMatches = useCallback(async (builderId: string, forceRefresh = false) => {
    if (!builderId) return;
    setLoading(true);
    setError(null);
    try {
      const data = forceRefresh
        ? await vobeApi.refreshMatches(builderId, 8)
        : await vobeApi.getMatches(builderId, 8);
      setMatches(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load matches");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeId) {
      loadMatches(activeId, false);
    }
  }, [activeId, loadMatches]);

  const handleApplyFilters = async () => {
    if (!activeId) return;
    setSavingFilters(true);
    setError(null);
    try {
      await vobeApi.updateDealbreakers(activeId, {
        commitment_level: commitment,
        max_tz_diff_hours: Number(maxTzDiff) || 6,
        equity_expectation: equity,
      });
      await reloadBuilders(activeId);
      await loadMatches(activeId, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update dealbreakers");
    } finally {
      setSavingFilters(false);
    }
  };

  const handleRequestIntro = async (targetId: string) => {
    if (!activeId) return;
    try {
      const res = await vobeApi.createIntro(activeId, targetId, introNotes[targetId] || "");
      setIntroSent((prev) => ({ ...prev, [targetId]: res.status }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to request intro");
    }
  };

  if (!buildersLoading && !activeBuilder) {
    return (
      <div className="border border-hairline bg-surface p-8 text-center">
        <h1 className="text-base font-semibold">No builders ingested yet</h1>
        <p className="mt-2 text-xs text-muted">
          Onboard a GitHub handle in the UI or run the seed script to populate 18 public tech builders.
        </p>
        <div className="mt-4 flex justify-center gap-3">
          <Link
            href="/onboard"
            className="border border-ink bg-ink px-4 py-2 text-xs font-medium text-surface"
          >
            Onboard Builder
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {activeBuilder && (
        <section className="border border-hairline bg-surface p-4">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-hairline pb-3">
            <div className="flex items-center gap-3">
              {activeBuilder.avatar_url && (
                <img
                  src={activeBuilder.avatar_url}
                  alt={activeBuilder.github_username}
                  className="h-10 w-10 border border-hairline object-cover"
                />
              )}
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold">{activeBuilder.display_name}</span>
                  <span className="font-mono text-xs text-muted">
                    @{activeBuilder.github_username}
                  </span>
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-2 font-mono text-[11px] text-muted">
                  <span className="text-ink">{activeBuilder.archetype}</span>
                  <span>|</span>
                  <span className="mono-metric">
                    exec {activeBuilder.execution_score.toFixed(1)}/100
                  </span>
                  <span>|</span>
                  <span>
                    UTC{activeBuilder.timezone_offset >= 0 ? "+" : ""}
                    {activeBuilder.timezone_offset}
                  </span>
                  <span>|</span>
                  <span>{activeBuilder.primary_stack.slice(0, 4).join(", ")}</span>
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <Link
                href="/screen"
                className="border border-hairline px-3 py-1.5 text-xs font-medium text-ink hover:border-ink"
              >
                Refine in Screening Chat
              </Link>
              <button
                type="button"
                onClick={() => loadMatches(activeId, true)}
                disabled={loading}
                className="inline-flex items-center gap-1.5 border border-ink bg-ink px-3 py-1.5 text-xs font-medium text-surface hover:opacity-90 disabled:opacity-50"
              >
                <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
                Re-rank
              </button>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap items-end gap-3">
            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">
                Commitment
              </label>
              <select
                value={commitment}
                onChange={(e) => setCommitment(e.target.value)}
                className="mt-1 h-8 border border-hairline bg-canvas px-2 text-xs text-ink focus:border-ink focus:outline-none"
              >
                <option value="full_time">full_time</option>
                <option value="part_time">part_time</option>
                <option value="hackathon">hackathon</option>
                <option value="any">any</option>
              </select>
            </div>

            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">
                Max TZ Diff (hrs)
              </label>
              <input
                type="number"
                min={0}
                max={24}
                value={maxTzDiff}
                onChange={(e) => setMaxTzDiff(e.target.value)}
                className="mt-1 h-8 w-24 border border-hairline bg-canvas px-2 font-mono text-xs text-ink focus:border-ink focus:outline-none"
              />
            </div>

            <div>
              <label className="block font-mono text-[10px] uppercase text-muted">
                Equity
              </label>
              <select
                value={equity}
                onChange={(e) => setEquity(e.target.value)}
                className="mt-1 h-8 border border-hairline bg-canvas px-2 text-xs text-ink focus:border-ink focus:outline-none"
              >
                <option value="equal_split">equal_split</option>
                <option value="flexible">flexible</option>
                <option value="paid_or_equity">paid_or_equity</option>
              </select>
            </div>

            <button
              type="button"
              onClick={handleApplyFilters}
              disabled={savingFilters}
              className="h-8 border border-hairline bg-subtle px-3 text-xs font-medium text-ink hover:border-ink disabled:opacity-50"
            >
              {savingFilters ? "Updating..." : "Apply Dealbreakers"}
            </button>
          </div>
        </section>
      )}

      {error && (
        <div className="border border-ink bg-subtle px-3 py-2 font-mono text-xs text-ink">
          Error: {error}
        </div>
      )}

      <div className="flex items-center justify-between">
        <h1 className="font-mono text-xs uppercase tracking-wider text-muted">
          Complementary Matches ({matches.length})
        </h1>
        <span className="font-mono text-[11px] text-muted">
          Ranked via two-sided pgvector cosine complementarity + SQL dealbreakers
        </span>
      </div>

      {loading && matches.length === 0 ? (
        <div className="border border-hairline bg-surface p-8 text-center font-mono text-xs text-muted">
          Computing two-sided pgvector matches and verifying repo citations...
        </div>
      ) : matches.length === 0 ? (
        <div className="border border-hairline bg-surface p-8 text-center text-xs text-muted">
          No candidates matched the active hard dealbreakers. Try widening Max TZ Diff or setting
          Commitment to any.
        </div>
      ) : (
        <div className="space-y-4">
          {matches.map((match) => {
            const matchPct = Math.round(match.total_score * 100);
            const compPct = Math.round(match.complementarity_score * 100);
            const status = introSent[match.target_builder_id];

            return (
              <article
                key={match.target_builder_id}
                className="border border-hairline bg-surface p-5"
              >
                <div className="flex flex-wrap items-start justify-between gap-4 border-b border-hairline pb-4">
                  <div className="flex items-start gap-3">
                    {match.avatar_url && (
                      <img
                        src={match.avatar_url}
                        alt={match.github_username}
                        className="h-11 w-11 border border-hairline object-cover"
                      />
                    )}
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold">{match.display_name}</span>
                        <a
                          href={`https://github.com/${match.github_username}`}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-0.5 font-mono text-xs text-muted hover:text-ink hover:underline"
                        >
                          @{match.github_username}
                          <ArrowUpRight className="h-3 w-3" />
                        </a>
                        <span className="border border-ink px-1.5 py-0.5 font-mono text-[10px] font-medium">
                          {match.archetype}
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[11px] text-muted">
                        <span>{match.location}</span>
                        <span>|</span>
                        <span>
                          UTC{match.timezone_offset >= 0 ? "+" : ""}
                          {match.timezone_offset}
                        </span>
                        <span>|</span>
                        <span>{match.commitment_level}</span>
                        <span>|</span>
                        <span>{match.equity_expectation}</span>
                        <span>|</span>
                        <span>exec {match.execution_score.toFixed(1)}/100</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-3">
                    <div className="text-right">
                      <div className="mono-metric text-lg font-semibold">{matchPct}% Fit</div>
                      <div className="mono-metric text-[11px] text-muted">
                        complementarity {compPct}%
                      </div>
                    </div>
                    <div
                      className={`inline-flex items-center gap-1 border px-2 py-1 font-mono text-[10px] ${
                        match.grounding_verified
                          ? "border-hairline bg-subtle text-ink"
                          : "border-ink bg-ink text-surface"
                      }`}
                    >
                      {match.grounding_verified ? (
                        <>
                          <CheckCircle2 className="h-3 w-3" />
                          Verified Grounding
                        </>
                      ) : (
                        <>
                          <AlertTriangle className="h-3 w-3" />
                          Partial Citation
                        </>
                      )}
                    </div>
                  </div>
                </div>

                {match.score_breakdown && Object.keys(match.score_breakdown).length > 0 && (
                  <div className="mt-3 grid grid-cols-2 gap-2 border border-hairline bg-canvas p-2.5 sm:grid-cols-5">
                    {[
                      { key: "forward_fit", label: "Forward" },
                      { key: "reverse_fit", label: "Reciprocity" },
                      { key: "archetype_synergy", label: "Synergy" },
                      { key: "execution_trust", label: "Execution" },
                      { key: "memory_alignment", label: "Memory" },
                    ].map(({ key, label }) => {
                      const val = Math.round((match.score_breakdown?.[key] ?? 0) * 100);
                      return (
                        <div key={key}>
                          <div className="flex items-center justify-between font-mono text-[10px] text-muted">
                            <span>{label}</span>
                            <span className="mono-metric text-ink">{val}%</span>
                          </div>
                          <div className="mt-1 h-1 w-full bg-subtle">
                            <div
                              className="h-1 bg-ink"
                              style={{ width: `${Math.min(100, Math.max(0, val))}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                <div className="mt-4 grid gap-4 md:grid-cols-2">
                  <div className="border border-hairline bg-canvas p-3.5">
                    <h2 className="font-mono text-[11px] font-semibold uppercase tracking-wider text-ink">
                      Why You Fit
                    </h2>
                    <ul className="mt-2.5 space-y-2.5">
                      {match.why_you_fit.map((bullet, idx) => (
                        <li key={idx} className="text-xs leading-relaxed text-ink">
                          <p>{bullet.claim}</p>
                          {bullet.evidence_refs.length > 0 && (
                            <div className="mt-1 flex flex-wrap gap-1">
                              {bullet.evidence_refs.map((ref) => (
                                <span
                                  key={ref}
                                  className="border border-hairline bg-surface px-1.5 py-0.5 font-mono text-[10px] text-muted"
                                >
                                  ref: {ref}
                                </span>
                              ))}
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="border border-hairline bg-canvas p-3.5">
                    <h2 className="font-mono text-[11px] font-semibold uppercase tracking-wider text-ink">
                      Why They Might Join You
                    </h2>
                    <ul className="mt-2.5 space-y-2.5">
                      {match.why_they_might_join.map((bullet, idx) => (
                        <li key={idx} className="text-xs leading-relaxed text-ink">
                          <p>{bullet.claim}</p>
                          {bullet.evidence_refs.length > 0 && (
                            <div className="mt-1 flex flex-wrap gap-1">
                              {bullet.evidence_refs.map((ref) => (
                                <span
                                  key={ref}
                                  className="border border-hairline bg-surface px-1.5 py-0.5 font-mono text-[10px] text-muted"
                                >
                                  ref: {ref}
                                </span>
                              ))}
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>

                {match.top_repos.length > 0 && (
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[10px] uppercase text-muted">
                      Proof-of-Work:
                    </span>
                    {match.top_repos.map((repo) => (
                      <a
                        key={repo.full_name}
                        href={repo.html_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 border border-hairline bg-subtle px-2 py-0.5 font-mono text-[11px] text-ink hover:border-ink"
                      >
                        <span>{repo.name}</span>
                        <span className="text-muted">
                          {repo.language} | {repo.stars}*
                        </span>
                      </a>
                    ))}
                  </div>
                )}

                <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-hairline pt-3">
                  <input
                    type="text"
                    placeholder="Optional note for double opt-in intro (e.g. shipping scope or idea)"
                    value={introNotes[match.target_builder_id] || ""}
                    onChange={(e) =>
                      setIntroNotes((prev) => ({
                        ...prev,
                        [match.target_builder_id]: e.target.value,
                      }))
                    }
                    className="h-8 min-w-[260px] flex-1 border border-hairline bg-canvas px-2.5 text-xs text-ink focus:border-ink focus:outline-none"
                  />

                  {status ? (
                    <Link
                      href="/intros"
                      className="border border-ink bg-subtle px-3 py-1.5 font-mono text-xs text-ink"
                    >
                      Intro Requested ({status}) - Open Queue
                    </Link>
                  ) : (
                    <button
                      type="button"
                      onClick={() => handleRequestIntro(match.target_builder_id)}
                      className="h-8 border border-ink bg-ink px-4 text-xs font-medium text-surface hover:opacity-90"
                    >
                      Request Double Opt-In Intro
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
