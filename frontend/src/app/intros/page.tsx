"use client";

import React, { useCallback, useEffect, useState } from "react";
import { IntroItem, vobeApi } from "@/lib/api";
import { useActiveBuilder } from "@/components/BuilderContext";

export default function IntrosPage() {
  const { activeBuilder, activeId, builders } = useActiveBuilder();
  const [intros, setIntros] = useState<IntroItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expandedPayloads, setExpandedPayloads] = useState<Record<string, boolean>>({});

  const [newTargetId, setNewTargetId] = useState("");
  const [newNote, setNewNote] = useState("");

  const loadIntros = useCallback(async (builderId: string) => {
    if (!builderId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await vobeApi.listIntros(builderId);
      setIntros(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load intro requests");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeId) {
      loadIntros(activeId);
    }
  }, [activeId, loadIntros]);

  const otherBuilders = builders.filter((b) => b.id !== activeId);

  const handleCreateIntro = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeId || !newTargetId) return;
    setError(null);
    try {
      await vobeApi.createIntro(activeId, newTargetId, newNote);
      setNewNote("");
      await loadIntros(activeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create intro request");
    }
  };

  const handleRespond = async (introId: string, accept: boolean) => {
    setBusyId(introId);
    setError(null);
    try {
      await vobeApi.respondIntro(introId, accept);
      await loadIntros(activeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to respond to intro");
    } finally {
      setBusyId(null);
    }
  };

  const handleSimulatePayment = async (introId: string, provider: "stripe" | "razorpay") => {
    setBusyId(introId);
    setError(null);
    try {
      await vobeApi.simulatePayment(introId, provider);
      setExpandedPayloads((prev) => ({ ...prev, [introId]: true }));
      await loadIntros(activeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to unlock intro");
    } finally {
      setBusyId(null);
    }
  };

  if (!activeBuilder) {
    return (
      <div className="border border-hairline bg-surface p-8 text-center text-xs text-muted">
        Select or onboard a builder first to manage double opt-in introductions.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="border-b border-hairline pb-4">
        <h1 className="text-lg font-semibold tracking-tight">
          Double Opt-In Intro Queue (@{activeBuilder.github_username})
        </h1>
        <p className="mt-1 text-xs text-muted">
          Intros require mutual acceptance before unlocking ($15 Stripe or INR 499 Razorpay HMAC-SHA256
          webhook verification) and dispatching grounded email and WhatsApp intro payloads.
        </p>
      </div>

      <form
        onSubmit={handleCreateIntro}
        className="flex flex-wrap items-end gap-3 border border-hairline bg-surface p-4"
      >
        <div className="min-w-[210px]">
          <label className="block font-mono text-[10px] uppercase text-muted">
            Target Builder
          </label>
          <select
            value={newTargetId}
            onChange={(e) => setNewTargetId(e.target.value)}
            className="mt-1 h-8 w-full border border-hairline bg-canvas px-2 font-mono text-xs text-ink focus:border-ink focus:outline-none"
          >
            <option value="">Select builder...</option>
            {otherBuilders.map((b) => (
              <option key={b.id} value={b.id}>
                @{b.github_username} ({b.archetype})
              </option>
            ))}
          </select>
        </div>

        <div className="min-w-[240px] flex-1">
          <label className="block font-mono text-[10px] uppercase text-muted">
            Intro Context Note
          </label>
          <input
            type="text"
            placeholder="Pitch the concrete problem or hackathon build..."
            value={newNote}
            onChange={(e) => setNewNote(e.target.value)}
            className="mt-1 h-8 w-full border border-hairline bg-canvas px-2.5 text-xs text-ink focus:border-ink focus:outline-none"
          />
        </div>

        <button
          type="submit"
          disabled={!newTargetId}
          className="h-8 border border-ink bg-ink px-4 text-xs font-medium text-surface hover:opacity-90 disabled:opacity-50"
        >
          Request Intro
        </button>
      </form>

      {error && (
        <div className="border border-ink bg-subtle px-3 py-2 font-mono text-xs text-ink">
          Error: {error}
        </div>
      )}

      {loading && intros.length === 0 ? (
        <div className="border border-hairline bg-surface p-8 text-center font-mono text-xs text-muted">
          Loading intro requests...
        </div>
      ) : intros.length === 0 ? (
        <div className="border border-hairline bg-surface p-8 text-center text-xs text-muted">
          No intro requests yet for @{activeBuilder.github_username}. Request one from the Matches
          feed or using the selector above.
        </div>
      ) : (
        <div className="space-y-4">
          {intros.map((intro) => {
            const isBusy = busyId === intro.id;
            const expanded = Boolean(expandedPayloads[intro.id]);
            return (
              <article key={intro.id} className="border border-hairline bg-surface p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold">
                        @{intro.requester_username}
                      </span>
                      <span className="font-mono text-xs text-muted">to</span>
                      <span className="font-mono text-xs font-semibold">
                        @{intro.target_username}
                      </span>
                      <span
                        className={`border px-2 py-0.5 font-mono text-[10px] uppercase ${
                          intro.status === "unlocked"
                            ? "border-ink bg-ink text-surface"
                            : intro.status === "both_accepted"
                            ? "border-ink bg-subtle text-ink"
                            : "border-hairline text-muted"
                        }`}
                      >
                        {intro.status}
                      </span>
                    </div>
                    <div className="mt-1 font-mono text-[11px] text-muted">
                      {intro.requester_archetype} + {intro.target_archetype}
                    </div>
                    {intro.note && (
                      <p className="mt-2 text-xs text-ink">Note: {intro.note}</p>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {intro.status === "pending_target" && (
                      <>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleRespond(intro.id, true)}
                          className="h-8 border border-ink bg-ink px-3 text-xs font-medium text-surface hover:opacity-90 disabled:opacity-50"
                        >
                          Simulate Target Accept
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleRespond(intro.id, false)}
                          className="h-8 border border-hairline px-3 text-xs text-muted hover:border-ink hover:text-ink disabled:opacity-50"
                        >
                          Decline
                        </button>
                      </>
                    )}

                    {intro.status === "both_accepted" && (
                      <>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleSimulatePayment(intro.id, "stripe")}
                          className="h-8 border border-ink bg-ink px-3 text-xs font-medium text-surface hover:opacity-90 disabled:opacity-50"
                        >
                          Unlock via Stripe ($15)
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleSimulatePayment(intro.id, "razorpay")}
                          className="h-8 border border-ink bg-subtle px-3 text-xs font-medium text-ink hover:bg-surface disabled:opacity-50"
                        >
                          Unlock via Razorpay (INR 499)
                        </button>
                      </>
                    )}

                    {intro.status === "unlocked" && intro.intro_payload && (
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedPayloads((prev) => ({
                            ...prev,
                            [intro.id]: !expanded,
                          }))
                        }
                        className="h-8 border border-hairline px-3 font-mono text-xs text-ink hover:border-ink"
                      >
                        {expanded ? "Hide Intro Payload" : "Inspect Email + WhatsApp Payload"}
                      </button>
                    )}
                  </div>
                </div>

                {intro.status === "unlocked" && (
                  <div className="mt-3 border-t border-hairline pt-2 font-mono text-[11px] text-muted">
                    Payment verified via {intro.payment_provider} | ref {intro.payment_ref} |{" "}
                    {intro.currency} {((intro.amount_minor || 0) / 100).toFixed(2)}
                  </div>
                )}

                {expanded && intro.intro_payload && (
                  <div className="mt-3 grid gap-3 border-t border-hairline pt-3 md:grid-cols-2">
                    <div className="border border-hairline bg-canvas p-3">
                      <div className="font-mono text-[10px] uppercase tracking-wider text-muted">
                        Email Dispatch Payload
                      </div>
                      <pre className="mt-2 overflow-x-auto font-mono text-[11px] leading-relaxed text-ink">
                        {JSON.stringify(intro.intro_payload.email, null, 2)}
                      </pre>
                    </div>
                    <div className="border border-hairline bg-canvas p-3">
                      <div className="font-mono text-[10px] uppercase tracking-wider text-muted">
                        WhatsApp Cloud API Payload
                      </div>
                      <pre className="mt-2 overflow-x-auto font-mono text-[11px] leading-relaxed text-ink">
                        {JSON.stringify(intro.intro_payload.whatsapp, null, 2)}
                      </pre>
                    </div>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
