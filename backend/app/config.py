"""Runtime configuration (environment variables, read once)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # repository root


def _bool(v: str | None, default: bool) -> bool:
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("ASCEND_DATA_DIR", ROOT / "backend" / "var")))
    # LLM: auto | none | ollama | anthropic
    llm_provider: str = field(default_factory=lambda: os.environ.get("LLM_PROVIDER", "auto").lower())
    anthropic_model: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5"))
    anthropic_effort: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_EFFORT", "low"))
    ollama_url: str = field(default_factory=lambda: os.environ.get("OLLAMA_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: os.environ.get("OLLAMA_MODEL", "qwen3.5:9b"))
    llm_timeout_s: float = field(default_factory=lambda: float(os.environ.get("LLM_TIMEOUT_S", "120")))
    llm_concurrency: int = field(default_factory=lambda: int(os.environ.get("LLM_CONCURRENCY", "2")))
    # orchestration
    max_concurrency: int = field(default_factory=lambda: int(os.environ.get("MAX_CONCURRENCY", "8")))
    agent_timeout_s: float = field(default_factory=lambda: float(os.environ.get("AGENT_TIMEOUT_S", "180")))
    agent_retries: int = field(default_factory=lambda: int(os.environ.get("AGENT_RETRIES", "2")))
    # uploads
    max_upload_mb: float = field(default_factory=lambda: float(os.environ.get("MAX_UPLOAD_MB", "10")))
    max_files_per_batch: int = field(default_factory=lambda: int(os.environ.get("MAX_FILES_PER_BATCH", "25")))
    max_pages: int = field(default_factory=lambda: int(os.environ.get("MAX_PDF_PAGES", "20")))
    # security: when API_TOKEN is set, mutating endpoints require "Authorization: Bearer <token>"
    api_token: str | None = field(default_factory=lambda: os.environ.get("API_TOKEN") or None)
    cors_origins: tuple = field(
        default_factory=lambda: tuple(
            o.strip() for o in os.environ.get("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()
        )
    )
    serve_frontend: bool = field(default_factory=lambda: _bool(os.environ.get("SERVE_FRONTEND"), True))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "ascend.sqlite3"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.upload_dir.mkdir(parents=True, exist_ok=True)
    return s
