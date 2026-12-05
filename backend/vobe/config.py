from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://vobe:vobe@postgres:5432/vobe"
    llm_provider: str = "auto"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_embed_model: str = "text-embedding-004"

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    openai_embed_model: str = "text-embedding-3-small"

    github_token: str = ""
    stripe_webhook_secret: str = "whsec_vobe_dev_stripe_secret"
    razorpay_webhook_secret: str = "whsec_vobe_dev_razorpay_secret"

    # Default embedding dimension matching text-embedding-004
    embedding_dim: int = 768

    @property
    def resolved_llm_provider(self) -> Literal["gemini", "openai", "mock"]:
        configured = (self.llm_provider or "auto").strip().lower()
        if configured == "gemini":
            return "gemini" if self.gemini_api_key else "mock"
        if configured == "openai":
            return "openai" if self.openai_api_key else "mock"
        if configured == "mock":
            return "mock"
        if self.gemini_api_key:
            return "gemini"
        if self.openai_api_key:
            return "openai"
        return "mock"

    @property
    def active_model_label(self) -> str:
        provider = self.resolved_llm_provider
        if provider == "gemini":
            return f"gemini:{self.gemini_model}"
        if provider == "openai":
            return f"openai:{self.openai_model}"
        return "mock:deterministic-v1"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings singleton."""
    return Settings()
