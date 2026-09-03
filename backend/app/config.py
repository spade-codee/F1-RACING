"""Application configuration."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Runtime settings, overridable by environment variables prefixed `RI_`.

    Defaults are chosen so the application runs with zero configuration:
    SQLite on disk, the synthetic data provider, CORS open to the local
    frontend. Nothing here needs to be set to see the platform working.
    """

    model_config = SettingsConfigDict(
        env_prefix="RI_", env_file=".env", extra="ignore"
    )

    app_name: str = "Race Intelligence"
    api_version: str = "0.1.0"
    debug: bool = False

    # Persistence. Point this at Postgres in production:
    #   RI_DATABASE_URL=postgresql+psycopg://user:pass@host:5432/race_intelligence
    # The schema in db/models.py is written for Postgres and runs on SQLite
    # unchanged, which is what lets the app start with no database to set up.
    database_url: str = "sqlite:///./race_intelligence.db"
    database_echo: bool = False

    # Data
    default_provider: str = "synthetic"

    # Simulation limits. These bound work the API will accept so a single
    # request cannot monopolise the process.
    max_simulations: int = 50_000
    max_concurrent_jobs: int = 4
    job_retention_s: int = 3600

    # CORS
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    )

    # AI Race Engineer. Without a key the engineer runs in deterministic mode:
    # it answers from the computed race state using templated reasoning and
    # never invents a number. With a key it may phrase the same facts more
    # naturally, but the facts still come from the simulation.
    anthropic_api_key: str | None = None
    engineer_model: str = "claude-sonnet-5"
    engineer_enabled: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
