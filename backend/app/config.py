"""Application settings, read from environment variables.

Every value has a safe default so the app runs locally with no configuration.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    app_name: str = "ChainCast AI"
    environment: str = field(default_factory=lambda: os.getenv("CHAINCAST_ENV", "development"))
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "CHAINCAST_DATABASE_URL", f"sqlite:///{(BASE_DIR / 'data' / 'chaincast.db').as_posix()}"
        )
    )
    cors_origins: list[str] = field(
        default_factory=lambda: _list(
            "CHAINCAST_CORS_ORIGINS", ["http://localhost:5173", "http://127.0.0.1:5173"]
        )
    )
    # Public base URL of the web app, used in links inside emails. On Render the
    # platform provides RENDER_EXTERNAL_URL, so it needs no manual setting there.
    public_url: str = field(
        default_factory=lambda: (
            os.getenv("CHAINCAST_PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or "http://localhost:5173"
        ).rstrip("/")
    )
    # Header carrying the real client IP, set by a trusted edge proxy that overwrites
    # any value the client sends (e.g. CF-Connecting-IP behind Cloudflare/Render).
    # Unset: use the connection's address. Used only for rate limiting.
    client_ip_header: str = field(default_factory=lambda: os.getenv("CHAINCAST_CLIENT_IP_HEADER", "").strip())
    # --- accounts -------------------------------------------------------------
    signup_enabled: bool = field(default_factory=lambda: _bool("CHAINCAST_SIGNUP_ENABLED", True))
    session_days: int = field(default_factory=lambda: int(os.getenv("CHAINCAST_SESSION_DAYS", "14")))
    # scrypt cost (N). 2**15 takes ~100 ms and 32 MiB per hash. Tests lower it.
    scrypt_n: int = field(default_factory=lambda: int(os.getenv("CHAINCAST_SCRYPT_N", str(2**15))))
    reset_token_minutes: int = 30
    invitation_days: int = 7
    # --- demo workspaces ------------------------------------------------------
    demo_enabled: bool = field(default_factory=lambda: _bool("CHAINCAST_DEMO_ENABLED", True))
    demo_hours: int = field(default_factory=lambda: int(os.getenv("CHAINCAST_DEMO_HOURS", "24")))
    # Each demo holds ~2.6 MB of generated data; cap how many exist at once.
    demo_max_active: int = field(default_factory=lambda: int(os.getenv("CHAINCAST_DEMO_MAX", "50")))
    # --- email (optional; any SMTP server, e.g. your own mailbox) --------------
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: int(os.getenv("SMTP_PORT", "587")))
    smtp_user: str = field(default_factory=lambda: os.getenv("SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", ""))
    smtp_from: str = field(default_factory=lambda: os.getenv("SMTP_FROM", ""))
    smtp_starttls: bool = field(default_factory=lambda: _bool("SMTP_STARTTLS", True))
    # Extra ISO 4217 codes to offer besides the built-in list, e.g. "VND,UAH".
    extra_currencies: list[str] = field(default_factory=lambda: _list("CHAINCAST_EXTRA_CURRENCIES", []))
    # Ollama is optional. When unreachable, the assistant answers from rules alone.
    ollama_url: str = field(default_factory=lambda: os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"))
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "llama3.2"))
    ollama_enabled: bool = field(default_factory=lambda: _bool("OLLAMA_ENABLED", True))
    ollama_timeout_seconds: float = field(
        default_factory=lambda: float(os.getenv("OLLAMA_TIMEOUT", "30"))
    )
    # Directory holding the built frontend; served by FastAPI when present.
    frontend_dist: Path = field(
        default_factory=lambda: Path(
            os.getenv("CHAINCAST_FRONTEND_DIST", str(BASE_DIR.parent / "frontend" / "dist"))
        )
    )
    max_upload_bytes: int = 2 * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def session_cookie(self) -> str:
        # The __Host- prefix makes browsers insist on Secure, Path=/ and no Domain.
        return "__Host-chaincast_session" if self.is_production else "chaincast_session"


settings = Settings()
