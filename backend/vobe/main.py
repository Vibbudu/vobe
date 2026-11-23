from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Dict

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from vobe.api.routes import router
from vobe.config import get_settings
from vobe.db.session import init_db
from vobe.telemetry import record_latency_ms


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title="VOBE API",
    version="0.1.0",
    description="Proof-of-work semantic matchmaker for startup co-founders and hackathon teammates.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def latency_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    record_latency_ms(elapsed_ms)
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"
    return response


app.include_router(router)


@app.get("/health")
async def health() -> Dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "service": "vobe",
        "llm_provider": settings.resolved_llm_provider,
        "model": settings.active_model_label,
    }
