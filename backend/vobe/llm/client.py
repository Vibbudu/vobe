from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from typing import Any, Dict, List, Optional, Type, TypeVar

from pydantic import BaseModel

from vobe.config import Settings, get_settings

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

# Concept groups give the deterministic fallback meaningful semantic overlap
# in 768-dim cosine space without requiring external model weights.
SEMANTIC_CLUSTERS: Dict[str, List[str]] = {
    "infra": [
        "rust",
        "go",
        "golang",
        "c",
        "cpp",
        "zig",
        "kubernetes",
        "docker",
        "linux",
        "distributed",
        "database",
        "postgres",
        "compiler",
        "systems",
        "kernel",
        "network",
        "grpc",
        "storage",
        "infra",
        "backend",
        "cracked infra engineer",
    ],
    "frontend": [
        "typescript",
        "javascript",
        "react",
        "nextjs",
        "next",
        "tailwind",
        "css",
        "ui",
        "ux",
        "design",
        "animation",
        "figma",
        "framer",
        "radix",
        "shadcn",
        "accessibility",
        "component",
        "browser",
        "design-obsessed frontend",
    ],
    "ai_ml": [
        "python",
        "pytorch",
        "llm",
        "ai",
        "ml",
        "agents",
        "rag",
        "vector",
        "embeddings",
        "inference",
        "transformers",
        "cuda",
        "evals",
        "fine-tuning",
        "ai systems builder",
    ],
    "devtools": [
        "cli",
        "sdk",
        "lsp",
        "linter",
        "bundler",
        "formatter",
        "testing",
        "developer",
        "devtools",
        "open-source",
        "parser",
        "devtools craftsman",
    ],
    "growth_gtm": [
        "growth",
        "distribution",
        "marketing",
        "seo",
        "analytics",
        "producthunt",
        "indiehackers",
        "saas",
        "revenue",
        "monetization",
        "launch",
        "community",
        "content",
        "pricing",
        "conversion",
        "gtm",
        "growth & distribution hustler",
    ],
    "product": [
        "fullstack",
        "full-stack",
        "product",
        "mvp",
        "startup",
        "shipping",
        "app",
        "web",
        "api",
        "fastapi",
        "full-stack product shipper",
    ],
}


def deterministic_embed(text: str, dim: int = 768) -> List[float]:
    """Generate a deterministic L2-normalized 768-dim vector with cluster alignment."""
    vec = [0.0] * dim
    lowered = text.lower()
    tokens = re.findall(r"[a-z0-9_+#.-]+", lowered)
    if not tokens:
        vec[0] = 1.0
        return vec

    for idx, token in enumerate(tokens):
        weight = 1.0 + (0.2 if idx < 12 else 0.0)
        digest = hashlib.sha256(f"tok:{token}".encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign * weight

        # Add bigram context for phrase specificity
        if idx + 1 < len(tokens):
            bi_digest = hashlib.sha256(
                f"bi:{token}:{tokens[idx + 1]}".encode("utf-8")
            ).digest()
            bi_bucket = int.from_bytes(bi_digest[:4], "big") % dim
            bi_sign = 1.0 if (bi_digest[4] & 1) == 0 else -1.0
            vec[bi_bucket] += bi_sign * 0.6

    # Project semantic concept clusters onto dedicated orthogonal basis slots
    for cluster_idx, (cluster_name, keywords) in enumerate(SEMANTIC_CLUSTERS.items()):
        hits = 0.0
        for kw in keywords:
            if kw in lowered:
                hits += 1.0
        if hits > 0:
            strength = min(3.5, 1.4 + 0.5 * hits)
            for sub in range(8):
                seed = f"cluster:{cluster_name}:{sub}".encode("utf-8")
                c_digest = hashlib.sha256(seed).digest()
                c_bucket = int.from_bytes(c_digest[:4], "big") % dim
                c_sign = 1.0 if (c_digest[4] & 1) == 0 else -1.0
                vec[c_bucket] += c_sign * strength

    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        vec[0] = 1.0
        return vec
    return [round(v / norm, 6) for v in vec]


def _extract_json_payload(prompt: str) -> Dict[str, Any]:
    marker = "CONTEXT_JSON:"
    if marker in prompt:
        raw = prompt.split(marker, 1)[1].strip()
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    match = re.search(r"\{.*\}", prompt, flags=re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return {}
    return {}


class LLMClient:
    """Unified async client for Gemini, OpenAI-compatible APIs, and deterministic mock."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    @property
    def provider(self) -> str:
        return self.settings.resolved_llm_provider

    async def embed(self, text: str) -> List[float]:
        provider = self.provider
        if provider == "gemini":
            try:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=self.settings.gemini_api_key)
                res = await client.aio.models.embed_content(
                    model=self.settings.gemini_embed_model,
                    contents=text,
                    config=types.EmbedContentConfig(
                        output_dimensionality=self.settings.embedding_dim
                    ),
                )
                values = list(res.embeddings[0].values)
                if len(values) == self.settings.embedding_dim:
                    return values
            except Exception as exc:
                logger.warning("Gemini embed failed, falling back to deterministic embed: %s", exc)

        if provider == "openai":
            try:
                from openai import AsyncOpenAI

                client = AsyncOpenAI(
                    api_key=self.settings.openai_api_key,
                    base_url=self.settings.openai_base_url,
                )
                res = await client.embeddings.create(
                    model=self.settings.openai_embed_model,
                    input=text,
                    dimensions=self.settings.embedding_dim,
                )
                values = list(res.data[0].embedding)
                if len(values) == self.settings.embedding_dim:
                    return values
            except Exception as exc:
                logger.warning("OpenAI embed failed, falling back to deterministic embed: %s", exc)

        return deterministic_embed(text, dim=self.settings.embedding_dim)

    async def generate_structured(
        self,
        prompt: str,
        system_prompt: str,
        response_model: Type[T],
    ) -> T:
        provider = self.provider
        if provider == "gemini":
            try:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=self.settings.gemini_api_key)
                res = await client.aio.models.generate_content(
                    model=self.settings.gemini_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        response_schema=response_model,
                        temperature=0.2,
                    ),
                )
                if res.parsed is not None and isinstance(res.parsed, response_model):
                    return res.parsed
                return response_model.model_validate_json(res.text)
            except Exception as exc:
                logger.warning("Gemini structured output failed, falling back to mock: %s", exc)

        if provider == "openai":
            try:
                from openai import AsyncOpenAI

                client = AsyncOpenAI(
                    api_key=self.settings.openai_api_key,
                    base_url=self.settings.openai_base_url,
                )
                schema_json = json.dumps(response_model.model_json_schema(), indent=2)
                completion = await client.chat.completions.create(
                    model=self.settings.openai_model,
                    messages=[
                        {
                            "role": "system",
                            "content": f"{system_prompt}\nReturn JSON matching this schema:\n{schema_json}",
                        },
                        {"role": "user", "content": prompt},
                    ],
                    response_format={"type": "json_object"},
                    temperature=0.2,
                )
                content = completion.choices[0].message.content or "{}"
                return response_model.model_validate_json(content)
            except Exception as exc:
                logger.warning("OpenAI structured output failed, falling back to mock: %s", exc)

        return self._mock_structured(prompt, response_model)

    async def chat_with_tools(
        self,
        messages: List[Dict[str, str]],
        system_prompt: str,
        tools: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        provider = self.provider
        if provider == "gemini":
            try:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=self.settings.gemini_api_key)
                declarations = [
                    types.FunctionDeclaration(
                        name=t["name"],
                        description=t["description"],
                        parameters=t["parameters"],
                    )
                    for t in tools
                ]
                history_text = "\n".join(
                    f"{m['role'].upper()}: {m['content']}" for m in messages[-10:]
                )
                res = await client.aio.models.generate_content(
                    model=self.settings.gemini_model,
                    contents=history_text,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        tools=[types.Tool(function_declarations=declarations)],
                        temperature=0.3,
                    ),
                )
                tool_calls: List[Dict[str, Any]] = []
                if res.function_calls:
                    for fc in res.function_calls:
                        tool_calls.append({"name": fc.name, "arguments": dict(fc.args or {})})
                return {"content": (res.text or "").strip(), "tool_calls": tool_calls}
            except Exception as exc:
                logger.warning("Gemini tool chat failed, falling back to mock: %s", exc)

        if provider == "openai":
            try:
                from openai import AsyncOpenAI

                client = AsyncOpenAI(
                    api_key=self.settings.openai_api_key,
                    base_url=self.settings.openai_base_url,
                )
                oai_tools = [{"type": "function", "function": t} for t in tools]
                oai_messages = [{"role": "system", "content": system_prompt}, *messages[-12:]]
                completion = await client.chat.completions.create(
                    model=self.settings.openai_model,
                    messages=oai_messages,
                    tools=oai_tools,
                    temperature=0.3,
                )
                msg = completion.choices[0].message
                tool_calls = []
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        tool_calls.append(
                            {
                                "name": tc.function.name,
                                "arguments": json.loads(tc.function.arguments or "{}"),
                            }
                        )
                return {"content": (msg.content or "").strip(), "tool_calls": tool_calls}
            except Exception as exc:
                logger.warning("OpenAI tool chat failed, falling back to mock: %s", exc)

        return self._mock_chat_with_tools(messages)

    def _mock_structured(self, prompt: str, response_model: Type[T]) -> T:
        payload = _extract_json_payload(prompt)
        model_name = response_model.__name__

        if model_name == "BuilderDNA":
            return response_model.model_validate(self._derive_mock_dna(payload))
        if model_name == "MatchExplanation":
            return response_model.model_validate(self._derive_mock_match_explanation(payload))

        raise ValueError(f"Unsupported mock structured model: {model_name}")

    def _derive_mock_dna(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        langs = [str(x) for x in payload.get("primary_stack", [])]
        repos = payload.get("repos", [])
        social = payload.get("social", {})
        metrics = payload.get("metrics", {})
        bio = str(payload.get("bio", ""))

        archetype_specs: Dict[str, Dict[str, Any]] = {
            "Cracked Infra Engineer": {
                "langs": {"rust", "zig", "c", "c++", "cpp", "go"},
                "keywords": {
                    "rust", "zig", "kernel", "compiler", "database", "distributed",
                    "kubernetes", "consensus", "raft", "storage", "network", "grpc",
                    "infra", "runtime", "event loop", "io_uring", "c++",
                },
                "complements": ["Design-Obsessed Frontend", "Growth & Distribution Hustler"],
                "complement_summary": (
                    "Needs a Design-Obsessed Frontend or Growth & Distribution Hustler who ships "
                    "polished UI, onboarding flows, and customer acquisition around deep systems infrastructure."
                ),
                "blind_spots": ["Public product positioning and high-velocity UI iteration"],
            },
            "Design-Obsessed Frontend": {
                "langs": {"css", "html", "svelte", "vue", "typescript", "javascript"},
                "keywords": {
                    "react", "next", "nextjs", "css", "tailwind", "ui", "ux", "animation",
                    "motion", "design", "component", "radix", "shadcn", "figma", "drawer",
                    "toast", "accessibility", "frontend", "primitives", "webgl", "canvas",
                },
                "complements": ["Cracked Infra Engineer", "AI Systems Builder"],
                "complement_summary": (
                    "Needs a Cracked Infra Engineer or AI Systems Builder to own backend throughput, "
                    "data pipelines, and resilient model orchestration."
                ),
                "blind_spots": ["Low-level distributed backend scaling and systems storage"],
            },
            "AI Systems Builder": {
                "langs": {"python", "cuda", "jupyter notebook"},
                "keywords": {
                    "llm", "pytorch", "rag", "eval", "evals", "agent", "agents",
                    "transformer", "cuda", "ml", "ai", "inference", "embedding",
                    "embeddings", "gpt", "training", "speculative", "vector",
                },
                "complements": ["Design-Obsessed Frontend", "Growth & Distribution Hustler"],
                "complement_summary": (
                    "Needs a Design-Obsessed Frontend or Growth & Distribution Hustler to turn "
                    "model workflows into an intuitive product with repeatable distribution."
                ),
                "blind_spots": ["Self-serve product UX and outbound distribution loops"],
            },
            "DevTools Craftsman": {
                "langs": {"rust", "go", "shell", "typescript"},
                "keywords": {
                    "cli", "linter", "formatter", "bundler", "sdk", "parser", "devtools",
                    "terminal", "lsp", "ripgrep", "compiler", "vite", "turbo", "testing",
                    "profiler", "package", "serialization", "crate",
                },
                "complements": ["Growth & Distribution Hustler", "Full-Stack Product Shipper"],
                "complement_summary": (
                    "Needs a Growth & Distribution Hustler or Full-Stack Product Shipper to package "
                    "developer ergonomics into commercial cloud workflows."
                ),
                "blind_spots": ["Enterprise pricing, sales loops, and non-technical buyer funnels"],
            },
            "Growth & Distribution Hustler": {
                "langs": {"sql", "typescript", "markdown"},
                "keywords": {
                    "saas", "growth", "marketing", "revenue", "indie", "launch", "seo",
                    "conversion", "funnel", "attribution", "analytics", "pricing",
                    "community", "distribution", "gtm", "producthunt", "indiehackers",
                },
                "complements": ["Cracked Infra Engineer", "AI Systems Builder"],
                "complement_summary": (
                    "Needs a Cracked Infra Engineer or AI Systems Builder to build defensible "
                    "technical moat behind validated customer distribution."
                ),
                "blind_spots": ["Deep backend systems architecture and custom infra optimization"],
            },
            "Full-Stack Product Shipper": {
                "langs": {"typescript", "python", "javascript", "ruby"},
                "keywords": {
                    "fullstack", "full-stack", "fastapi", "postgres", "postgresql",
                    "stripe", "razorpay", "webhook", "invoice", "mvp", "api", "crud",
                    "billing", "starter", "saas",
                },
                "complements": ["Cracked Infra Engineer", "Growth & Distribution Hustler"],
                "complement_summary": (
                    "Needs either a specialized Cracked Infra Engineer for deep technical moat "
                    "or a Growth & Distribution Hustler to scale acquisition."
                ),
                "blind_spots": ["Hyper-specialized systems optimization or dedicated GTM growth"],
            },
        }

        scores: Dict[str, float] = {name: 0.0 for name in archetype_specs}
        lowered_bio = bio.lower()

        def _count_kw_hits(text: str, keywords: set) -> int:
            hits = 0
            for kw in keywords:
                if re.search(rf"\b{re.escape(kw)}\b", text):
                    hits += 1
            return hits

        for arch_name, spec in archetype_specs.items():
            for idx, lang in enumerate(langs[:4]):
                if lang.lower() in spec["langs"]:
                    scores[arch_name] += 4.5 if idx == 0 else (2.5 if idx == 1 else 1.2)
            scores[arch_name] += 2.2 * _count_kw_hits(lowered_bio, spec["keywords"])

            for repo in repos:
                r_text = (
                    f"{repo.get('name', '')} {repo.get('description', '')} {repo.get('language', '')}"
                ).lower()
                star_weight = min(3.5, 1.0 + 0.45 * math.log1p(max(0, int(repo.get("stars") or 0))))
                hits = _count_kw_hits(r_text, spec["keywords"])
                if hits > 0:
                    scores[arch_name] += star_weight * hits

        if social.get("indiehackers") or social.get("producthunt"):
            scores["Growth & Distribution Hustler"] += 4.5

        archetype = max(scores.items(), key=lambda kv: kv[1])[0]
        if max(scores.values()) <= 0.0:
            archetype = "Full-Stack Product Shipper"

        chosen = archetype_specs[archetype]
        complements = chosen["complements"]
        complement_summary = chosen["complement_summary"]
        blind_spots = chosen["blind_spots"]

        repo_text = " ".join(
            f"{r.get('name', '')} {r.get('description', '')} {r.get('language', '')}"
            for r in repos
        ).lower()
        combined = f"{' '.join(langs).lower()} {repo_text} {lowered_bio}"

        shipped = int(metrics.get("shipped_repos", 0))
        commits_90d = int(metrics.get("commits_90d", 0))
        total_stars = int(metrics.get("total_stars", 0))
        avg_readme = float(metrics.get("avg_readme_score", 0.0))
        shipped_ratio = float(metrics.get("shipped_ratio", 1.0 if shipped > 0 else 0.0))

        raw_exec = (
            min(30.0, shipped * 2.2)
            + min(30.0, commits_90d * 0.28)
            + min(25.0, math.log1p(max(0, total_stars)) * 2.7)
            + min(15.0, avg_readme * 0.15)
        )
        # Penalize fork-heavy profiles so low-signal fork collectors do not outrank shippers.
        if shipped_ratio < 0.35:
            raw_exec *= max(0.35, 0.55 + shipped_ratio)
        execution_score = round(min(98.0, max(18.0, raw_exec)), 1)

        if commits_90d >= 80:
            cadence = "High-velocity daily shipper"
        elif commits_90d >= 30:
            cadence = "Consistent weekly shipper"
        elif shipped >= 5:
            cadence = "Burst project shipper"
        else:
            cadence = "Selective builder"

        obsessions = self._extract_obsessions(combined, langs)
        top_repo = repos[0]["name"] if repos else "public repositories"
        strengths = [
            f"Shipped {shipped} original repositories led by {top_repo}",
            f"Recorded {commits_90d} recent commits across {', '.join(langs[:3]) or 'core stack'}",
            f"Average README documentation score of {avg_readme:.0f}/100 across top repos",
        ]

        summary = (
            f"{archetype} with {shipped} shipped repositories, {total_stars} total stars, "
            f"and {commits_90d} commits over the past 90 days across {', '.join(langs[:3]) or 'mixed languages'}."
        )

        return {
            "archetype": archetype,
            "execution_score": execution_score,
            "shipping_cadence": cadence,
            "primary_stack": langs[:6] if langs else ["Python", "TypeScript"],
            "domain_obsessions": obsessions,
            "strengths": strengths,
            "blind_spots": blind_spots,
            "ideal_complement_archetypes": complements,
            "ideal_complement_summary": complement_summary,
            "summary": summary,
        }

    def _extract_obsessions(self, combined: str, langs: List[str]) -> List[str]:
        tag_map = [
            ("developer-tools", ["cli", "sdk", "linter", "formatter", "devtools", "terminal", "lsp"]),
            ("distributed-systems", ["distributed", "raft", "consensus", "database", "storage", "queue"]),
            ("design-systems", ["ui", "component", "tailwind", "css", "animation", "shadcn", "radix"]),
            ("ai-infrastructure", ["llm", "rag", "agent", "embedding", "inference", "pytorch", "eval"]),
            ("web-frameworks", ["react", "next", "fastapi", "vue", "typescript", "api"]),
            ("open-source-infra", ["linux", "container", "docker", "kernel", "rust", "zig"]),
            ("indie-saas", ["saas", "indie", "launch", "stripe", "analytics", "product"]),
        ]
        found = [label for label, kws in tag_map if any(kw in combined for kw in kws)]
        if not found:
            found = [lang.lower() for lang in langs[:3]] or ["software-engineering"]
        return found[:4]

    def _derive_mock_match_explanation(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        src = payload.get("source", {})
        tgt = payload.get("target", {})
        memories = payload.get("memories", [])

        src_repos = src.get("repos", [])
        tgt_repos = tgt.get("repos", [])
        src_top = src_repos[0] if src_repos else {}
        tgt_top = tgt_repos[0] if tgt_repos else {}
        tgt_second = tgt_repos[1] if len(tgt_repos) > 1 else tgt_top

        src_repo_name = src_top.get("name", "")
        tgt_repo_name = tgt_top.get("name", "")
        tgt_second_name = tgt_second.get("name", "")

        src_arch = src.get("archetype", "Builder")
        tgt_arch = tgt.get("archetype", "Builder")
        tgt_user = tgt.get("github_username", "target")
        src_user = src.get("github_username", "source")

        why_you_fit: List[Dict[str, Any]] = []
        if tgt_repo_name:
            why_you_fit.append(
                {
                    "claim": (
                        f"@{tgt_user} operates as a {tgt_arch} (execution {tgt.get('execution_score', 0):.0f}/100), "
                        f"demonstrated in {tgt_repo_name} ({tgt_top.get('language', 'Multi')} with {tgt_top.get('stars', 0)} stars), "
                        f"complementing your {src_arch} profile."
                    ),
                    "evidence_refs": [tgt_repo_name],
                }
            )
        if tgt_second_name and tgt_second_name != tgt_repo_name:
            why_you_fit.append(
                {
                    "claim": (
                        f"Recent shipping proof in {tgt_second_name} ({tgt_second.get('commits_90d', 0)} commits/90d, "
                        f"README quality {tgt_second.get('readme_score', 0):.0f}/100) reduces execution risk."
                    ),
                    "evidence_refs": [tgt_second_name],
                }
            )
        if memories:
            mem_text = memories[0].get("content", "")
            ref = tgt_repo_name or tgt_arch
            why_you_fit.append(
                {
                    "claim": f"Aligns with your stated screening priority: {mem_text}",
                    "evidence_refs": [ref] if tgt_repo_name else [],
                }
            )
        if not why_you_fit:
            why_you_fit.append(
                {
                    "claim": f"@{tgt_user} brings {tgt_arch} strengths that balance your {src_arch} focus.",
                    "evidence_refs": [tgt.get("peak_coding_hours", "commit_cadence")],
                }
            )

        why_they_join: List[Dict[str, Any]] = []
        if src_repo_name:
            why_they_join.append(
                {
                    "claim": (
                        f"Your proof-of-work in {src_repo_name} ({src_top.get('stars', 0)} stars, "
                        f"{src.get('commits_90d', 0)} recent commits) provides immediate {src_arch} ownership they currently lack."
                    ),
                    "evidence_refs": [src_repo_name],
                }
            )
        why_they_join.append(
            {
                "claim": (
                    f"Shared {tgt.get('commitment_level', 'full_time')} commitment and compatible timezone window "
                    f"(UTC{src.get('timezone_offset', 0):+d} vs UTC{tgt.get('timezone_offset', 0):+d}) keeps shipping velocity high."
                ),
                "evidence_refs": [src_repo_name] if src_repo_name else [src_user],
            }
        )

        return {
            "why_you_fit": why_you_fit,
            "why_they_might_join": why_they_join,
            "summary": (
                f"Complementary {src_arch} and {tgt_arch} pairing backed by "
                f"{src_repo_name or src_user} and {tgt_repo_name or tgt_user}."
            ),
        }

    def _mock_chat_with_tools(self, messages: List[Dict[str, str]]) -> Dict[str, Any]:
        last_user = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                last_user = msg.get("content", "")
                break

        lowered = last_user.lower()
        tool_calls: List[Dict[str, Any]] = []
        notes: List[str] = []

        # Detect commitment & dealbreaker updates
        dealbreaker_args: Dict[str, Any] = {}
        if "hackathon" in lowered or "weekend" in lowered:
            dealbreaker_args["commitment_level"] = "hackathon"
            notes.append("commitment set to hackathon")
        elif "full-time" in lowered or "full time" in lowered or "startup" in lowered:
            dealbreaker_args["commitment_level"] = "full_time"
            notes.append("commitment set to full_time")
        elif "part-time" in lowered or "part time" in lowered:
            dealbreaker_args["commitment_level"] = "part_time"
            notes.append("commitment set to part_time")

        tz_match = re.search(r"(\d+)\s*(?:hour|hr|hrs)", lowered)
        if tz_match:
            dealbreaker_args["max_tz_diff_hours"] = int(tz_match.group(1))
            notes.append(f"max timezone overlap set to {tz_match.group(1)}h")

        if "equal" in lowered or "50/50" in lowered or "50-50" in lowered:
            dealbreaker_args["equity_expectation"] = "equal_split"
            notes.append("equity preference set to equal_split")
        elif "flexible" in lowered:
            dealbreaker_args["equity_expectation"] = "flexible"
            notes.append("equity preference set to flexible")

        if dealbreaker_args:
            tool_calls.append({"name": "update_dealbreakers", "arguments": dealbreaker_args})

        # Detect red lines
        red_line_tags: List[str] = []
        for kw, tag in [
            ("crypto", "crypto"),
            ("web3", "web3"),
            ("blockchain", "blockchain"),
            ("agency", "agency"),
            ("consulting", "consulting"),
            ("junior", "junior"),
            ("php", "php"),
            ("java", "java"),
        ]:
            if f"no {kw}" in lowered or f"avoid {kw}" in lowered or f"not {kw}" in lowered:
                red_line_tags.append(tag)
        if red_line_tags:
            tool_calls.append(
                {
                    "name": "save_memory",
                    "arguments": {
                        "category": "red_line",
                        "content": last_user.strip(),
                        "tags": red_line_tags,
                    },
                }
            )
            notes.append(f"added red-line filters ({', '.join(red_line_tags)})")

        # Detect project idea or partner preference
        pref_tags: List[str] = []
        for kw in [
            "frontend",
            "design",
            "ui",
            "growth",
            "distribution",
            "gtm",
            "rust",
            "python",
            "ai",
            "agents",
            "infra",
            "devtools",
            "saas",
            "typescript",
            "react",
        ]:
            if kw in lowered:
                pref_tags.append(kw)

        if any(p in lowered for p in ["building", "idea", "working on", "launch", "product"]):
            tool_calls.append(
                {
                    "name": "save_memory",
                    "arguments": {
                        "category": "project_idea",
                        "content": last_user.strip(),
                        "tags": pref_tags or ["startup-idea"],
                    },
                }
            )
            notes.append("saved project idea to long-term memory")
        elif pref_tags or (not dealbreaker_args and not red_line_tags and len(last_user.strip()) > 6):
            tool_calls.append(
                {
                    "name": "save_memory",
                    "arguments": {
                        "category": "preference",
                        "content": last_user.strip(),
                        "tags": pref_tags or ["partner-preference"],
                    },
                }
            )
            notes.append("saved partner preference to long-term memory")

        # Always preview live re-ranked matches when constraints or preferences change
        tool_calls.append({"name": "preview_matches", "arguments": {"limit": 3}})

        if notes:
            reply = (
                f"Updated your profile ({'; '.join(notes)}) and refreshed your complementary match ranking. "
                "Tell me about any technical red lines, equity expectations, or what you want to ship in the first 30 days."
            )
        else:
            reply = (
                "Logged that context and pulled your current top complementary candidates. "
                "Are you optimizing for a weekend hackathon sprint or a full-time company, and which stack or GTM gaps do you want covered?"
            )

        return {"content": reply, "tool_calls": tool_calls}


def get_llm_client() -> LLMClient:
    return LLMClient(get_settings())
