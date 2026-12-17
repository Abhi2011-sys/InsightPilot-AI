"""Environment-backed application settings."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    app_name: str = "InsightPilot AI API"
    app_env: str = "development"
    database_url: str = "sqlite:///data/insightpilot.db"
    frontend_origin: str = "http://localhost:3000"
    max_upload_size_mb: int = 50
    ai_enabled: bool = False
    ai_provider: str = ""
    ai_api_key: str = ""
    ai_model: str = ""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )


settings = Settings()

if settings.max_upload_size_mb < 1:
    raise ValueError("MAX_UPLOAD_SIZE_MB must be at least 1")
