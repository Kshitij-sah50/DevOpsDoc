"""Application configuration loaded from environment variables with safe defaults."""

from dataclasses import dataclass
import os
from pathlib import Path


def _parse_bool(value: str | None, default: bool = False) -> bool:
    """Parse a boolean environment variable string safely."""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _detect_container() -> bool:
    """Detect if the application is running inside a Docker container."""
    if os.getenv("CONTAINERIZED") is not None:
        return _parse_bool(os.getenv("CONTAINERIZED"))
    return Path("/.dockerenv").exists()


@dataclass(frozen=True)
class Settings:
    """Runtime settings for DevOpsDock (contains no secrets)."""

    app_name: str
    app_version: str
    app_tagline: str
    app_env: str
    app_port: int
    containerized: bool
    history_limit: int
    latency_warn_ms: float
    probe_timeout_sec: float
    sample_service_url: str | None
    static_dir: Path
    db_path: Path

    @classmethod
    def from_env(
        cls,
        *,
        static_dir: Path | None = None,
        db_path: Path | None = None,
    ) -> "Settings":
        """Build a Settings instance from environment variables."""
        base_dir = Path(__file__).resolve().parent.parent
        resolved_static = static_dir if static_dir is not None else base_dir / "static"
        default_db = Path(os.getenv("DB_PATH", str(base_dir / "data" / "devopsdock.db")))
        resolved_db = db_path if db_path is not None else default_db

        raw_limit = int(os.getenv("HISTORY_LIMIT", "30"))
        history_limit = max(5, min(raw_limit, 200))

        raw_sample = os.getenv("SAMPLE_SERVICE_URL", "").strip()
        sample_url = raw_sample if raw_sample else None

        return cls(
            app_name=os.getenv("APP_NAME", "DevOpsDock"),
            app_version=os.getenv("APP_VERSION", "2.0.0"),
            app_tagline=os.getenv(
                "APP_TAGLINE",
                "Build. Containerize. Deploy. Monitor.",
            ),
            app_env=os.getenv("APP_ENV", "local"),
            app_port=int(os.getenv("APP_PORT", "8000")),
            containerized=_detect_container(),
            history_limit=history_limit,
            latency_warn_ms=max(20.0, float(os.getenv("LATENCY_WARN_MS", "250.0"))),
            probe_timeout_sec=max(0.5, float(os.getenv("PROBE_TIMEOUT_SEC", "3.0"))),
            sample_service_url=sample_url,
            static_dir=resolved_static,
            db_path=resolved_db,
        )
