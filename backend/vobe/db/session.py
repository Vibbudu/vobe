from __future__ import annotations

from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from vobe.config import get_settings
from vobe.db.models import Base

settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    pool_recycle=1800,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(
            text(
                "ALTER TABLE matches "
                "ADD COLUMN IF NOT EXISTS score_breakdown JSONB NOT NULL DEFAULT '{}'::jsonb"
            )
        )
        await conn.execute(
            text(
                "ALTER TABLE eval_runs "
                "ADD COLUMN IF NOT EXISTS ndcg_at_3 DOUBLE PRECISION NOT NULL DEFAULT 0.0"
            )
        )
        await conn.execute(
            text(
                "ALTER TABLE eval_runs "
                "ADD COLUMN IF NOT EXISTS mrr DOUBLE PRECISION NOT NULL DEFAULT 0.0"
            )
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_builders_dna_embedding_hnsw "
                "ON builders USING hnsw (dna_embedding vector_cosine_ops) "
                "WITH (m = 16, ef_construction = 64)"
            )
        )
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_builders_complement_embedding_hnsw "
                "ON builders USING hnsw (complement_embedding vector_cosine_ops) "
                "WITH (m = 16, ef_construction = 64)"
            )
        )
