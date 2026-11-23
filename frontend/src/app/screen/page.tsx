"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Trash2, Send } from "lucide-react";
import { ChatMessageItem, MemoryItem, RankedMatch, vobeApi } from "@/lib/api";
import { useActiveBuilder } from "@/components/BuilderContext";

const QUICK_PROMPTS = [
  "I want a design-obsessed frontend co-founder experienced with React motion primitives.",
  "Red line: no crypto or agency projects.",
  "Switch me to hackathon commitment within 8 hours timezone overlap.",
  "Building an open-source eval harness for autonomous agents.",
];

export default function ScreenPage() {
  const { activeBuilder, activeId, reloadBuilders } = useActiveBuilder();
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [topMatches, setTopMatches] = useState<RankedMatch[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadState = useCallback(async (builderId: string) => {
    if (!builderId) return;
    setLoading(true);
    setError(null);
    try {
      const [hist, matches] = await Promise.all([
        vobeApi.getChatHistory(builderId),
        vobeApi.getMatches(builderId, 3),
      ]);
      setMessages(hist.messages);
      setMemories(hist.memories);
      setTopMatches(matches.slice(0, 3));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load screening history");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeId) {
      loadState(activeId);
    }
  }, [activeId, loadState]);

  const sendMessage = async (text: string) => {
    const clean = text.trim();
    if (!clean || !activeId || sending) return;

    const optimisticUser: ChatMessageItem = {
      id: `local-${Date.now()}`,
      role: "user",
      content: clean,
      tool_calls: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setInput("");
    setSending(true);
    setError(null);

    try {
      const res = await vobeApi.sendChatTurn(activeId, clean);
      setMessages((prev) => [...prev, res.assistant_message]);
      setMemories(res.memories);
      setTopMatches(res.top_matches);
      await reloadBuilders(activeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat turn failed");
    } finally {
      setSending(false);
    }
  };

  const handleDeleteMemory = async (memoryId: string) => {
    if (!activeId) return;
    try {
      await vobeApi.deleteMemory(memoryId);
      setMemories((prev) => prev.filter((m) => m.id !== memoryId));
      const refreshed = await vobeApi.refreshMatches(activeId, 3);
      setTopMatches(refreshed.slice(0, 3));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove memory");
    }
  };

  if (!activeBuilder) {
    return (
      <div className="border border-hairline bg-surface p-8 text-center text-xs text-muted">
        Select or onboard a builder first to start a screening session.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="border-b border-hairline pb-4">
        <h1 className="text-lg font-semibold tracking-tight">
          Stateful Screening Agent (@{activeBuilder.github_username})
        </h1>
        <p className="mt-1 text-xs text-muted">
          Uncover hidden partner preferences, hard red lines, and project ideas. Extracted insights
          persist in Postgres and immediately re-rank complementary matches.
        </p>
      </div>

      {error && (
        <div className="border border-ink bg-subtle px-3 py-2 font-mono text-xs text-ink">
          Error: {error}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-12">
        <section className="flex h-[620px] flex-col border border-hairline bg-surface lg:col-span-7">
          <div className="border-b border-hairline px-4 py-2.5">
            <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
              Screening Transcript
            </span>
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-4">
            {loading && messages.length === 0 ? (
              <div className="font-mono text-xs text-muted">Loading conversation history...</div>
            ) : messages.length === 0 ? (
              <div className="border border-hairline bg-canvas p-4 text-xs text-muted">
                No screening turns yet. Share what you want to build, your timezone/commitment
                constraints, or any hard red lines below.
              </div>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`border p-3 ${
                    msg.role === "user"
                      ? "ml-8 border-ink bg-subtle"
                      : "mr-8 border-hairline bg-canvas"
                  }`}
                >
                  <div className="font-mono text-[10px] uppercase tracking-wider text-muted">
                    {msg.role === "user" ? `@${activeBuilder.github_username}` : "vobe-agent"}
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-xs leading-relaxed text-ink">
                    {msg.content}
                  </p>
                  {msg.tool_calls && msg.tool_calls.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5 border-t border-hairline pt-2">
                      {msg.tool_calls.map((tc, idx) => (
                        <span
                          key={idx}
                          className="border border-hairline bg-surface px-1.5 py-0.5 font-mono text-[10px] text-muted"
                        >
                          tool: {tc.name}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>

          <div className="border-t border-hairline bg-canvas p-3">
            <div className="mb-2 flex flex-wrap gap-1.5">
              {QUICK_PROMPTS.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => sendMessage(q)}
                  disabled={sending}
                  className="border border-hairline bg-surface px-2 py-1 text-left text-[11px] text-muted hover:border-ink hover:text-ink disabled:opacity-50"
                >
                  {q}
                </button>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendMessage(input);
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Share a preference, red line, project idea, or dealbreaker..."
                disabled={sending}
                className="h-9 flex-1 border border-hairline bg-surface px-3 text-xs text-ink focus:border-ink focus:outline-none"
              />
              <button
                type="submit"
                disabled={sending || !input.trim()}
                className="inline-flex h-9 items-center gap-1.5 border border-ink bg-ink px-4 text-xs font-medium text-surface hover:opacity-90 disabled:opacity-50"
              >
                <Send className="h-3 w-3" />
                {sending ? "Thinking..." : "Send"}
              </button>
            </form>
          </div>
        </section>

        <aside className="space-y-5 lg:col-span-5">
          <div className="border border-hairline bg-surface p-4">
            <div className="flex items-center justify-between border-b border-hairline pb-2.5">
              <h2 className="font-mono text-[11px] uppercase tracking-wider text-muted">
                Long-Term Memory ({memories.length})
              </h2>
              <span className="font-mono text-[10px] text-muted">Postgres persisted</span>
            </div>

            {memories.length === 0 ? (
              <p className="mt-3 text-xs text-muted">
                No active screening memories yet. Send a message to extract preferences or red lines.
              </p>
            ) : (
              <ul className="mt-3 max-h-[240px] space-y-2 overflow-y-auto">
                {memories.map((mem) => (
                  <li
                    key={mem.id}
                    className="flex items-start justify-between gap-2 border border-hairline bg-canvas p-2.5"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="border border-ink px-1.5 py-0.5 font-mono text-[10px] font-medium">
                          {mem.category}
                        </span>
                        {mem.tags.map((tag) => (
                          <span
                            key={tag}
                            className="border border-hairline px-1.5 py-0.5 font-mono text-[10px] text-muted"
                          >
                            {tag}
                          </span>
                        ))}
                      </div>
                      <p className="mt-1.5 text-xs text-ink">{mem.content}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDeleteMemory(mem.id)}
                      aria-label="Remove memory"
                      className="p-1 text-muted hover:text-ink"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="border border-hairline bg-surface p-4">
            <div className="flex items-center justify-between border-b border-hairline pb-2.5">
              <h2 className="font-mono text-[11px] uppercase tracking-wider text-muted">
                Live Top 3 Re-Ranked Matches
              </h2>
              <Link href="/" className="font-mono text-[10px] text-ink hover:underline">
                Full Feed
              </Link>
            </div>

            <div className="mt-3 space-y-2.5">
              {topMatches.length === 0 ? (
                <p className="text-xs text-muted">No matches satisfy current filters.</p>
              ) : (
                topMatches.map((m, idx) => (
                  <div key={m.target_builder_id} className="border border-hairline bg-canvas p-3">
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs text-muted">#{idx + 1}</span>
                          <span className="truncate text-xs font-semibold">
                            @{m.github_username}
                          </span>
                        </div>
                        <div className="mt-0.5 font-mono text-[11px] text-muted">
                          {m.archetype} | {m.primary_stack.slice(0, 3).join(", ")}
                        </div>
                      </div>
                      <div className="mono-metric text-sm font-semibold">
                        {Math.round(m.total_score * 100)}%
                      </div>
                    </div>
                    {m.why_you_fit[0] && (
                      <p className="mt-1.5 text-[11px] leading-snug text-muted">
                        {m.why_you_fit[0].claim}
                      </p>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
