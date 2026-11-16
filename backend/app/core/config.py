"""Bootstrap configuration.

Only what the application needs before it can reach its database lives in the
environment. Everything else is configured from the Admin panel.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", extra="ignore")

    database_url: str = "postgresql://postgres:postgres@localhost:5432/safedig_agent"
    app_master_key: str = ""
    jwt_secret: str = ""
    jwt_expire_minutes: int = 480
    storage_root: str = str(BACKEND_ROOT / "storage")
    cors_origins: str = "http://localhost:5173"
    worker_concurrency: int = 2
    max_stage_attempts: int = 3
    stage_lock_minutes: int = 30

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
