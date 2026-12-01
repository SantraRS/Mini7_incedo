"""Application settings loaded from environment variables and .env."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for integrations and local development."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    llm_provider: str = "ollama"
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen2.5:3b-instruct"
    llm_fallback_model: str = ""
    llm_groundedness_enabled: bool = False
    llm_api_key: str = "ollama"
    llm_timeout_seconds: float = 60.0
    llm_max_tokens: int = 256
    llm_num_ctx: int = 4096
    database_url: str = "postgresql://dispute:dispute@localhost:5432/disputes"
    mock_bank_api_url: str = "http://localhost:8001"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
