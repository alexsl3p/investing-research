"""Application configuration loaded from environment / .env file."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "AI Research Agent"
    # Security
    secret_key: str = "dev-secret-change-me"
    app_password: str = "admin"          # single-user MVP login password
    app_user_email: str = "user@local"
    api_token: str = ""                  # optional Bearer token for the API

    # Storage
    database_url: str = "sqlite:///./data/app.db"
    data_dir: str = "./data"

    # AI providers: auto -> pick first configured, mock only if nothing configured
    ai_provider: str = "auto"            # auto | openai | anthropic | mock
    embedding_provider: str = "auto"     # auto | openai | mock
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_base_url: str = "https://api.anthropic.com"
    embed_dim: int = 1536

    # Cost control
    mode: str = "balanced"               # economy | balanced | deep
    monthly_cost_limit_usd: float = 50.0

    # Limits
    max_upload_mb: int = 20
    max_text_chars: int = 800_000
    request_timeout_seconds: float = 30.0

    # Worker
    worker_poll_seconds: float = 2.0
    job_max_attempts: int = 3


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
