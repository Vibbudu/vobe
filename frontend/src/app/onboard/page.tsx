"use client";

import React, { useState } from "react";
import Link from "next/link";
import { BuilderDetail, vobeApi } from "@/lib/api";
import { useActiveBuilder } from "@/components/BuilderContext";

export default function OnboardPage() {
  const { reloadBuilders } = useActiveBuilder();
  const [githubUsername, setGithubUsername] = useState("");
  const [xHandle, setXHandle] = useState("");
  const [portfolioUrl, setPortfolioUrl] = useState("");
  const [indiehackersUrl, setIndiehackersUrl] = useState("");
  const [producthuntUrl, setProducthuntUrl] = useState("");
  const [location, setLocation] = useState("");
  const [timezoneOffset, setTimezoneOffset] = useState("0");
  const [maxTzDiff, setMaxTzDiff] = useState("8");
  const [commitment, setCommitment] = useState("full_time");
  const [roleSeeking, setRoleSeeking] = useState("any");
  const [equity, setEquity] = useState("equal_split");
  const [remoteOk, setRemoteOk] = useState(true);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<BuilderDetail | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!githubUsername.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const detail = await vobeApi.ingestBuilder({
        github_username: githubUsername.trim(),
        x_handle: xHandle.trim() || null,
        portfolio_url: portfolioUrl.trim() || null,
        indiehackers_url: indiehackersUrl.trim() || null,
        producthunt_url: producthuntUrl.trim() || null,
        location: location.trim() || null,
        timezone_offset: Number(timezoneOffset) || 0,
        max_tz_diff_hours: Number(maxTzDiff) || 8,
        commitment_level: commitment,
        role_seeking: roleSeeking,
        equity_expectation: equity,
        remote_ok: remoteOk,
      });
      setResult(detail);
      await reloadBuilders(detail.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to ingest builder profile");
    } finally {
      setSubmitting(false);
    }
  };

  const metrics = (result?.raw_signals?.metrics || {}) as Record<string, unknown>;

  return (
    <div className="space-y-6">
      <div className="border-b border-hairline pb-4">
        <h1 className="text-lg font-semibold tracking-tight">Ingest Proof-of-Work Profile</h1>
        <p className="mt-1 text-xs text-muted">
          Enter a public GitHub username and optional social URLs. VOBE extracts commit cadence,
          shipped vs. forked ratio, README quality, and dense pgvector Builder DNA embeddings.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleSubmit}
          className="space-y-4 border border-hairline bg-surface p-5 lg:col-span-5"
        >
          <div>
            <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
              GitHub Username *
            </label>
            <input
              type="text"
              required
              placeholder="e.g. charliermarsh"
              value={githubUsername}
              onChange={(e) => setGithubUsername(e.target.value)}
              className="mt-1.5 h-9 w-full border border-hairline bg-canvas px-3 font-mono text-xs text-ink focus:border-ink focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                X / Twitter Handle
              </label>
              <input
                type="text"
                placeholder="@handle"
                value={xHandle}
                onChange={(e) => setXHandle(e.target.value)}
                className="mt-1.5 h-9 w-full border border-hairline bg-canvas px-3 font-mono text-xs text-ink focus:border-ink focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                Portfolio URL
              </label>
              <input
                type="text"
                placeholder="https://example.com"
                value={portfolioUrl}
                onChange={(e) => setPortfolioUrl(e.target.value)}
                className="mt-1.5 h-9 w-full border border-hairline bg-canvas px-3 font-mono text-xs text-ink focus:border-ink focus:outline-none"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                IndieHackers URL
              </label>
              <input
                type="text"
                placeholder="https://indiehackers.com/..."
                value={indiehackersUrl}
                onChange={(e) => setIndiehackersUrl(e.target.value)}
                className="mt-1.5 h-9 w-full border border-hairline bg-canvas px-3 font-mono text-xs text-ink focus:border-ink focus:outline-none"
              />
            </div>
            <div>
              <label className="block font-mono text-[11px] uppercase tracking-wider text-muted">
                ProductHunt URL
              </label>
              <input
                type="text"
                placeholder="https://producthunt.com/@..."
                value={producthuntUrl}
                onChange={(e) => setProducthuntUrl(e.target.value)}
                className="mt-1.5 h-9 w-full border border-hairline bg-canvas px-3 font-mono text-xs text-ink focus:border-ink focus:outline-none"
              />
            </div>
          </div>

          <div className="border-t border-hairline pt-4">
            <div className="mb-3 font-mono text-[11px] uppercase tracking-wider text-muted">
              Hard Dealbreakers
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-muted">Commitment</label>
                <select
                  value={commitment}
                  onChange={(e) => setCommitment(e.target.value)}
                  className="mt-1 h-9 w-full border border-hairline bg-canvas px-2.5 text-xs text-ink focus:border-ink focus:outline-none"
                >
                  <option value="full_time">Full-time startup</option>
                  <option value="part_time">Part-time nights/weekends</option>
                  <option value="hackathon">Hackathon sprint</option>
                  <option value="any">Any commitment</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-muted">Equity Split</label>
                <select
                  value={equity}
                  onChange={(e) => setEquity(e.target.value)}
                  className="mt-1 h-9 w-full border border-hairline bg-canvas px-2.5 text-xs text-ink focus:border-ink focus:outline-none"
                >
                  <option value="equal_split">Equal split (50/50)</option>
                  <option value="flexible">Flexible</option>
                  <option value="paid_or_equity">Paid or equity</option>
                </select>
              </div>
            </div>

            <div className="mt-3 grid grid-cols-3 gap-3">
              <div>
                <label className="block text-xs text-muted">Location</label>
                <input
                  type="text"
                  placeholder="SF / Remote"
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  className="mt-1 h-9 w-full border border-hairline bg-canvas px-2.5 text-xs text-ink focus:border-ink focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs text-muted">UTC Offset</label>
                <input
                  type="number"
                  min={-12}
                  max={14}
                  value={timezoneOffset}
                  onChange={(e) => setTimezoneOffset(e.target.value)}
                  className="mt-1 h-9 w-full border border-hairline bg-canvas px-2.5 font-mono text-xs text-ink focus:border-ink focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs text-muted">Max TZ Diff (h)</label>
                <input
                  type="number"
                  min={0}
                  max={24}
                  value={maxTzDiff}
                  onChange={(e) => setMaxTzDiff(e.target.value)}
                  className="mt-1 h-9 w-full border border-hairline bg-canvas px-2.5 font-mono text-xs text-ink focus:border-ink focus:outline-none"
                />
              </div>
            </div>

            <div className="mt-3 grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-muted">Partner Role Seeking</label>
                <select
                  value={roleSeeking}
                  onChange={(e) => setRoleSeeking(e.target.value)}
                  className="mt-1 h-9 w-full border border-hairline bg-canvas px-2.5 text-xs text-ink focus:border-ink focus:outline-none"
                >
                  <option value="any">Any complementary</option>
                  <option value="product_design">Product / Frontend Design</option>
                  <option value="backend_infra">Backend / Infra</option>
                  <option value="growth_gtm">Growth / GTM</option>
                  <option value="ai_ml">AI / ML Systems</option>
                </select>
              </div>
              <div className="flex items-end pb-2">
                <label className="flex items-center gap-2 text-xs text-ink">
                  <input
                    type="checkbox"
                    checked={remoteOk}
                    onChange={(e) => setRemoteOk(e.target.checked)}
                    className="h-3.5 w-3.5 accent-ink"
                  />
                  Remote collaboration OK
                </label>
              </div>
            </div>
          </div>

          {error && (
            <div className="border border-ink bg-subtle px-3 py-2 font-mono text-xs text-ink">
              Error: {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="h-9 w-full border border-ink bg-ink px-4 text-xs font-medium text-surface hover:opacity-90 disabled:opacity-50"
          >
            {submitting ? "Ingesting GitHub signals..." : "Analyze and Create Builder DNA"}
          </button>
        </form>

        <div className="border border-hairline bg-surface p-5 lg:col-span-7">
          {!result ? (
            <div className="flex h-full min-h-[360px] flex-col items-center justify-center text-center">
              <div className="font-mono text-xs text-muted">
                Extracted Builder DNA will appear here after ingestion.
              </div>
              <p className="mt-2 max-w-sm text-xs text-muted">
                The profiler evaluates non-forked shipped repositories, 90-day commit cadence,
                peak coding hours in UTC, and README structure.
              </p>
            </div>
          ) : (
            <div className="space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-hairline pb-4">
                <div className="flex items-center gap-3">
                  {result.avatar_url && (
                    <img
                      src={result.avatar_url}
                      alt={result.github_username}
                      className="h-11 w-11 border border-hairline object-cover"
                    />
                  )}
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold">{result.display_name}</span>
                      <span className="font-mono text-xs text-muted">
                        @{result.github_username}
                      </span>
                    </div>
                    <div className="mt-0.5 font-mono text-xs text-ink">{result.archetype}</div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Link
                    href="/"
                    className="border border-ink bg-ink px-3 py-1.5 text-xs font-medium text-surface"
                  >
                    View Matches
                  </Link>
                  <Link
                    href="/screen"
                    className="border border-hairline px-3 py-1.5 text-xs font-medium text-ink hover:border-ink"
                  >
                    Screen Preferences
                  </Link>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="font-mono text-[10px] uppercase text-muted">Execution</div>
                  <div className="mono-metric mt-1 text-base font-semibold">
                    {result.execution_score.toFixed(1)}/100
                  </div>
                </div>
                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="font-mono text-[10px] uppercase text-muted">90d Commits</div>
                  <div className="mono-metric mt-1 text-base font-semibold">
                    {String(metrics.commits_90d ?? 0)}
                  </div>
                </div>
                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="font-mono text-[10px] uppercase text-muted">Shipped Ratio</div>
                  <div className="mono-metric mt-1 text-base font-semibold">
                    {Math.round(Number(metrics.shipped_ratio ?? 0) * 100)}%
                  </div>
                </div>
                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="font-mono text-[10px] uppercase text-muted">Peak UTC</div>
                  <div className="mono-metric mt-1 truncate text-xs font-semibold">
                    {result.peak_coding_hours.split(" ")[0]}
                  </div>
                </div>
              </div>

              <div>
                <div className="font-mono text-[11px] uppercase tracking-wider text-muted">
                  Builder Summary
                </div>
                <p className="mt-1 text-xs leading-relaxed text-ink">
                  {result.builder_dna?.summary}
                </p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {result.primary_stack.map((lang) => (
                    <span
                      key={lang}
                      className="border border-hairline bg-subtle px-2 py-0.5 font-mono text-[11px]"
                    >
                      {lang}
                    </span>
                  ))}
                  {result.domain_obsessions.map((tag) => (
                    <span
                      key={tag}
                      className="border border-hairline px-2 py-0.5 font-mono text-[11px] text-muted"
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              </div>

              <div>
                <div className="font-mono text-[11px] uppercase tracking-wider text-muted">
                  Ideal Complement
                </div>
                <p className="mt-1 text-xs text-ink">
                  {result.builder_dna?.ideal_complement_summary}
                </p>
              </div>

              <div>
                <div className="mb-2 font-mono text-[11px] uppercase tracking-wider text-muted">
                  Top Shipped Repositories ({result.repos.length})
                </div>
                <div className="divide-y divide-hairline border border-hairline">
                  {result.repos.slice(0, 5).map((repo) => (
                    <div key={repo.full_name} className="flex items-start justify-between gap-3 p-2.5">
                      <div className="min-w-0">
                        <a
                          href={repo.html_url}
                          target="_blank"
                          rel="noreferrer"
                          className="font-mono text-xs font-medium text-ink hover:underline"
                        >
                          {repo.full_name}
                        </a>
                        {repo.description && (
                          <p className="mt-0.5 truncate text-xs text-muted">{repo.description}</p>
                        )}
                      </div>
                      <div className="mono-metric shrink-0 text-[11px] text-muted">
                        {repo.language} | {repo.stars}* | readme {repo.readme_score.toFixed(0)}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
