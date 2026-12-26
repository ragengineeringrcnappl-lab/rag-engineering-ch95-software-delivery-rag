"""Runtime configuration, loaded from environment variables (12-factor style).

Every secret has a development default so `docker compose up` works out of the box.
`validate()` refuses those defaults when ENVIRONMENT=production.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DEV_SECRET_MARKER = "change-me"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    service_name: str
    environment: str
    database_url: str
    identity_secret: str
    decision_signing_key: str
    service_secret: str
    control_plane_url: str
    control_plane_timeout_seconds: float
    decision_ttl_seconds: int
    embedding_model_id: str
    embedding_dimensions: int
    fixtures_dir: str
    index_on_start: bool
    demo_identity_enabled: bool
    index_generated_and_vendor: bool
    alignment_lookback_hours: float

    def validate(self) -> None:
        if self.environment != "production":
            return
        for name, value in (
            ("IDENTITY_SECRET", self.identity_secret),
            ("DECISION_SIGNING_KEY", self.decision_signing_key),
            ("SERVICE_SECRET", self.service_secret),
        ):
            if value == DEV_SECRET_MARKER or len(value) < 32:
                raise RuntimeError(f"{name} must be a strong secret (32+ chars) in production")
        if self.demo_identity_enabled:
            raise RuntimeError("DEMO_IDENTITY_ENABLED must be false in production")
        if self.index_generated_and_vendor:
            raise RuntimeError("INDEX_GENERATED_AND_VENDOR must be false in production")


def load_settings() -> Settings:
    settings = Settings(
        service_name=os.getenv("SERVICE_NAME", "data-plane"),
        environment=os.getenv("ENVIRONMENT", "development"),
        database_url=os.getenv("DATABASE_URL", "postgresql://swd:swd@localhost:5432/software_delivery"),
        identity_secret=os.getenv("IDENTITY_SECRET", DEV_SECRET_MARKER),
        decision_signing_key=os.getenv("DECISION_SIGNING_KEY", DEV_SECRET_MARKER),
        service_secret=os.getenv("SERVICE_SECRET", DEV_SECRET_MARKER),
        control_plane_url=os.getenv("CONTROL_PLANE_URL", "http://localhost:8001"),
        control_plane_timeout_seconds=float(os.getenv("CONTROL_PLANE_TIMEOUT_SECONDS", "2.0")),
        decision_ttl_seconds=int(os.getenv("DECISION_TTL_SECONDS", "300")),
        embedding_model_id=os.getenv("EMBEDDING_MODEL_ID", "local-hash-1536"),
        embedding_dimensions=int(os.getenv("EMBEDDING_DIMENSIONS", "1536")),
        fixtures_dir=os.getenv("FIXTURES_DIR", "/app/data/fixtures"),
        index_on_start=_env_bool("INDEX_ON_START", False),
        demo_identity_enabled=_env_bool("DEMO_IDENTITY_ENABLED", True),
        index_generated_and_vendor=_env_bool("INDEX_GENERATED_AND_VENDOR", False),
        alignment_lookback_hours=float(os.getenv("ALIGNMENT_LOOKBACK_HOURS", "6")),
    )
    settings.validate()
    return settings
