"""Lightweight in-memory latency ring buffer for API diagnostics."""

from __future__ import annotations

from collections import deque
from typing import Any, Deque, Dict

REQUEST_LATENCIES_MS: Deque[float] = deque(maxlen=500)


def record_latency_ms(duration_ms: float) -> None:
    """Record a non-negative request latency sample in milliseconds."""
    REQUEST_LATENCIES_MS.append(round(max(0.0, duration_ms), 2))


def get_latency_stats() -> Dict[str, Any]:
    """Compute p50/p95 latency summary over the recent sample window."""
    samples = sorted(REQUEST_LATENCIES_MS)
    if not samples:
        return {"p50": 0.0, "p95": 0.0, "samples": 0}
    n = len(samples)
    # Index clamping protects small sample windows
    p50 = samples[min(n - 1, int(0.50 * (n - 1)))]
    p95 = samples[min(n - 1, int(0.95 * (n - 1)))]
    return {"p50": p50, "p95": p95, "samples": n}


def reset_latency_stats() -> None:
    """Clear all recorded latency samples."""
    REQUEST_LATENCIES_MS.clear()
