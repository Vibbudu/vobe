export const API_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface RepoItem {
  id?: string;
  name: string;
  full_name: string;
  description: string;
  language: string;
  stars: number;
  forks?: number;
  is_fork?: boolean;
  commits_90d: number;
  readme_score: number;
  html_url: string;
}

export interface MemoryItem {
  id: string;
  category: string;
  content: string;
  tags: string[];
  created_at: string;
}

export interface BuilderSummary {
  id: string;
  github_username: string;
  display_name: string;
  avatar_url: string;
  location: string;
  timezone_offset: number;
  max_tz_diff_hours: number;
  remote_ok: boolean;
  commitment_level: string;
  role_seeking: string;
  equity_expectation: string;
  archetype: string;
  execution_score: number;
  peak_coding_hours: string;
  primary_stack: string[];
  domain_obsessions: string[];
}

export interface BuilderDNA {
  archetype: string;
  execution_score: number;
  shipping_cadence: string;
  primary_stack: string[];
  domain_obsessions: string[];
  strengths: string[];
  blind_spots: string[];
  ideal_complement_archetypes: string[];
  ideal_complement_summary: string;
  summary: string;
}

export interface BuilderDetail extends BuilderSummary {
  bio: string;
  x_handle?: string | null;
  portfolio_url?: string | null;
  indiehackers_url?: string | null;
  producthunt_url?: string | null;
  raw_signals: {
    metrics?: Record<string, unknown>;
    social?: Record<string, unknown>;
  };
  builder_dna: BuilderDNA;
  repos: RepoItem[];
  memories: MemoryItem[];
  created_at: string;
  updated_at: string;
}

export interface EvidenceBullet {
  claim: string;
  evidence_refs: string[];
}

export interface RankedMatch {
  target_builder_id: string;
  github_username: string;
  display_name: string;
  avatar_url: string;
  location: string;
  timezone_offset: number;
  commitment_level: string;
  equity_expectation: string;
  archetype: string;
  execution_score: number;
  peak_coding_hours: string;
  primary_stack: string[];
  domain_obsessions: string[];
  total_score: number;
  complementarity_score: number;
  score_breakdown?: Record<string, number>;
  why_you_fit: EvidenceBullet[];
  why_they_might_join: EvidenceBullet[];
  cited_repos: string[];
  grounding_verified: boolean;
  summary: string;
  top_repos: RepoItem[];
}

export interface ChatToolCall {
  name: string;
  arguments: Record<string, unknown>;
  result?: Record<string, unknown>;
}

export interface ChatMessageItem {
  id: string;
  role: "user" | "assistant" | "tool";
  content: string;
  tool_calls: ChatToolCall[];
  created_at: string;
}

export interface ChatHistoryResponse {
  session_id: string;
  messages: ChatMessageItem[];
  memories: MemoryItem[];
}

export interface ChatTurnResponse {
  session_id: string;
  assistant_message: ChatMessageItem;
  memories: MemoryItem[];
  top_matches: RankedMatch[];
}

export interface IntroItem {
  id: string;
  requester_id: string;
  requester_username: string;
  requester_archetype: string;
  target_id: string;
  target_username: string;
  target_archetype: string;
  status: "pending_target" | "both_accepted" | "unlocked" | "declined";
  note: string;
  payment_provider?: string | null;
  amount_minor?: number | null;
  currency?: string | null;
  payment_ref?: string | null;
  intro_payload?: {
    email?: Record<string, unknown>;
    whatsapp?: Record<string, unknown>;
  } | null;
  created_at: string;
  unlocked_at?: string | null;
}

export interface EvalCaseResult {
  case_id: string;
  category: string;
  passed: boolean;
  detail: string;
  metrics: Record<string, unknown>;
}

export interface EvalRunItem {
  id?: string;
  model_name: string;
  total_cases: number;
  precision_at_3: number;
  ndcg_at_3?: number;
  mrr?: number;
  hallucination_rate: number;
  citation_grounding_rate: number;
  dealbreaker_compliance: number;
  memory_rerank_lift: number;
  results: EvalCaseResult[];
  created_at?: string;
}

export interface SystemMetrics {
  builders_indexed: number;
  repos_indexed: number;
  active_memories: number;
  matches_cached: number;
  grounding_verified_rate: number;
  latency_ms: {
    p50: number;
    p95: number;
    samples: number;
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) {
        detail = String(body.detail);
      }
    } catch {
      // keep status message
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const vobeApi = {
  health: () =>
    request<{ status: string; service: string; llm_provider: string; model: string }>("/health"),
  listBuilders: () => request<BuilderSummary[]>("/api/builders"),
  getBuilder: (id: string) => request<BuilderDetail>(`/api/builders/${id}`),
  ingestBuilder: (payload: Record<string, unknown>) =>
    request<BuilderDetail>("/api/builders/ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateDealbreakers: (id: string, payload: Record<string, unknown>) =>
    request<BuilderDetail>(`/api/builders/${id}/dealbreakers`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getMatches: (id: string, limit = 8) =>
    request<RankedMatch[]>(`/api/matches/${id}?limit=${limit}`),
  refreshMatches: (id: string, limit = 8) =>
    request<RankedMatch[]>(`/api/matches/${id}/refresh?limit=${limit}`, {
      method: "POST",
    }),
  getChatHistory: (id: string) => request<ChatHistoryResponse>(`/api/chat/${id}/history`),
  sendChatTurn: (id: string, message: string) =>
    request<ChatTurnResponse>(`/api/chat/${id}`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  deleteMemory: (memoryId: string) =>
    request<{ deleted: boolean }>(`/api/memories/${memoryId}`, {
      method: "DELETE",
    }),
  listIntros: (builderId: string) => request<IntroItem[]>(`/api/intros/${builderId}`),
  createIntro: (requesterId: string, targetId: string, note: string) =>
    request<{ id: string; status: string }>("/api/intros", {
      method: "POST",
      body: JSON.stringify({ requester_id: requesterId, target_id: targetId, note }),
    }),
  respondIntro: (introId: string, accept: boolean) =>
    request<{ id: string; status: string }>(`/api/intros/${introId}/respond`, {
      method: "POST",
      body: JSON.stringify({ accept }),
    }),
  simulatePayment: (introId: string, provider: "stripe" | "razorpay") =>
    request<IntroItem>(`/api/intros/${introId}/simulate-payment`, {
      method: "POST",
      body: JSON.stringify({ provider }),
    }),
  listEvals: () => request<EvalRunItem[]>("/api/evals"),
  runEvals: () =>
    request<EvalRunItem>("/api/evals/run", {
      method: "POST",
    }),
  getMetrics: () => request<SystemMetrics>("/api/metrics"),
};
