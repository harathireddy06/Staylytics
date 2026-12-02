"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

_EPHEMERAL_DEV_SECRET: str = secrets.token_hex(32)

# Absolute paths derived from this file's location (never depends on CWD)
APP_DIR: Path = Path(__file__).resolve().parent
BACKEND_DIR: Path = APP_DIR.parent
STORAGE_DIR: Path = APP_DIR / "storage"
DATA_DIR: Path = BACKEND_DIR / "data"
UPLOADS_DIR: Path = BACKEND_DIR / "uploads"
ENV_FILE: Path = BACKEND_DIR / ".env"

if ENV_FILE.exists():
    load_dotenv(dotenv_path=ENV_FILE, override=False)


class Settings(BaseSettings):
    """Runtime settings for the HOT-04 backend."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "HOT-04 Guest Complaint Root-Cause Intelligence"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    CORS_ORIGINS: str = (
        "http://localhost:3000,http://localhost:5173,"
        "http://127.0.0.1:3000,http://127.0.0.1:5173"
    )

    AI_PROVIDER: str = "local_ml"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    SIMILARITY_THRESHOLD: float = 0.68
    DBSCAN_EPS: float = 0.44
    DBSCAN_MIN_SAMPLES: int = 2

    MAX_IMAGE_SIZE_MB: int = 5
    ALLOWED_IMAGE_EXTENSIONS: str = ".jpg,.jpeg,.png,.webp"

    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    STAFF_INVITE_CODE: str = ""
    MANAGER_INVITE_CODE: str = ""
    AUTH_COOKIE_SECURE: bool = False

    @property
    def cors_origins_list(self) -> List[str]:
        origins = [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
        return origins or ["http://localhost:3000", "http://localhost:5173"]

    @property
    def allowed_extensions_set(self) -> set[str]:
        return {
            ext.strip().lower()
            for ext in self.ALLOWED_IMAGE_EXTENSIONS.split(",")
            if ext.strip()
        }

    @property
    def max_image_bytes(self) -> int:
        return self.MAX_IMAGE_SIZE_MB * 1024 * 1024

    def has_valid_gemini_key(self) -> bool:
        key = (self.GEMINI_API_KEY or os.getenv("GEMINI_API_KEY", "")).strip()
        return bool(key) and not key.startswith("your_")

    def has_valid_openai_key(self) -> bool:
        key = (self.OPENAI_API_KEY or os.getenv("OPENAI_API_KEY", "")).strip()
        return bool(key) and not key.startswith("your_")

    def get_jwt_secret(self) -> str:
        secret = (self.JWT_SECRET_KEY or os.getenv("JWT_SECRET_KEY", "")).strip()
        if not secret or secret.startswith("change_this"):
            return _EPHEMERAL_DEV_SECRET
        return secret

    def active_ai_provider(self) -> str:
        provider = (self.AI_PROVIDER or "local_ml").strip().lower()
        if provider == "local_ml":
            return "local_ml"
        if provider == "gemini" and self.has_valid_gemini_key():
            return "gemini"
        if provider == "openai" and self.has_valid_openai_key():
            return "openai"
        if provider != "fallback":
            if self.has_valid_gemini_key():
                return "gemini"
            if self.has_valid_openai_key():
                return "openai"
            return "local_ml"
        return "fallback"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
