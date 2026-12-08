"""Application configuration, limits, CORS origins, and filesystem paths."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"

DEFAULT_DATABASE_URL = f"sqlite:///{(DATA_DIR / 'seo_audits.db').as_posix()}"
DATABASE_URL = os.getenv("SEO_AUDIT_DATABASE_URL", DEFAULT_DATABASE_URL)

# CORS restricted strictly to actual frontend origins (comma-separated override allowed).
_RAW_ORIGINS = os.getenv(
    "SEO_AUDIT_CORS_ORIGINS",
    "http://127.0.0.1:8000,http://localhost:8000",
)
ALLOWED_ORIGINS: list[str] = [
    origin.strip() for origin in _RAW_ORIGINS.split(",") if origin.strip()
]

# Request and execution limits.
MAX_CONCURRENT_AUDITS = int(os.getenv("MAX_CONCURRENT_AUDITS", "5"))
AUDIT_QUEUE_TIMEOUT_SECONDS = float(os.getenv("AUDIT_QUEUE_TIMEOUT_SECONDS", "0.5"))
AUDIT_EXECUTION_TIMEOUT_SECONDS = float(os.getenv("AUDIT_EXECUTION_TIMEOUT_SECONDS", "25.0"))
MAX_REQUEST_BODY_BYTES = int(os.getenv("MAX_REQUEST_BODY_BYTES", "8192"))

APP_TITLE = "SEO Automation & Website Audit Tool"
APP_DESCRIPTION = "Modular FastAPI on-page SEO audit tool with SSRF-safe fetching and persistence."
APP_VERSION = "1.3.0"
