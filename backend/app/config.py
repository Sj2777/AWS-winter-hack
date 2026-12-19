"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

AuthMode = Literal["cognito", "dev"]


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or raw.strip() == "":
        return default
    val = raw.strip().lower()
    if val in {"1", "true", "yes", "on"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean value: {raw!r}")


def _parse_int(raw: str | None, default: int, name: str) -> int:
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer for {name}: {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the Shaadi Seating Solver backend."""

    env: str = "prod"
    auth_mode: AuthMode = "cognito"
    senior_age: int = 60
    low_buffer_pct: int = 5
    debug_routes: bool = False
    solver_time_limit_sec: int = 15
    solver_seed: int = 42
    max_request_body_bytes: int = 2 * 1024 * 1024
    cognito_issuer: str = ""
    cognito_client_id: str = ""
    table_name: str = ""
    blueprints_bucket: str = ""
    guest_token_secret: str = "local-dev-guest-token-secret"

    def __post_init__(self) -> None:
        if self.auth_mode not in ("cognito", "dev"):
            raise ValueError(f"Invalid AUTH_MODE: {self.auth_mode!r}. Expected 'cognito' or 'dev'.")
        if self.auth_mode == "dev" and self.env != "local":
            raise RuntimeError(
                "Refusing to start: AUTH_MODE=dev is only permitted when ENV=local "
                f"(got ENV={self.env!r})."
            )
        if self.env != "local" and not self.table_name.strip():
            raise RuntimeError(
                "Refusing to start: TABLE_NAME is required when ENV != local "
                f"(got ENV={self.env!r})."
            )
        if self.env != "local" and not self.blueprints_bucket.strip():
            raise RuntimeError(
                "Refusing to start: BLUEPRINTS_BUCKET is required when ENV != local "
                f"(got ENV={self.env!r})."
            )
        if self.auth_mode == "cognito" and (
            not self.cognito_issuer.strip() or not self.cognito_client_id.strip()
        ):
            raise RuntimeError(
                "Refusing to start: COGNITO_ISSUER and COGNITO_CLIENT_ID are required "
                "when AUTH_MODE=cognito."
            )
        if self.senior_age < 0:
            raise ValueError("SENIOR_AGE must be >= 0.")
        if not 0 <= self.low_buffer_pct <= 100:
            raise ValueError("LOW_BUFFER_PCT must be between 0 and 100.")
        if self.solver_time_limit_sec < 0:
            raise ValueError("SOLVER_TIME_LIMIT_SEC must be >= 0.")
        if self.max_request_body_bytes <= 0:
            raise ValueError("MAX_REQUEST_BODY_BYTES must be > 0.")

    @classmethod
    def from_env(cls) -> Settings:
        """Load and validate settings from process environment variables."""
        env = os.environ.get("ENV", "prod").strip() or "prod"
        auth_mode_raw = os.environ.get("AUTH_MODE", "cognito").strip().lower() or "cognito"
        if auth_mode_raw not in ("cognito", "dev"):
            raise ValueError(f"Invalid AUTH_MODE: {auth_mode_raw!r}. Expected 'cognito' or 'dev'.")
        auth_mode: AuthMode = auth_mode_raw  # type: ignore[assignment]
        senior_age = _parse_int(os.environ.get("SENIOR_AGE"), 60, "SENIOR_AGE")
        low_buffer_pct = _parse_int(os.environ.get("LOW_BUFFER_PCT"), 5, "LOW_BUFFER_PCT")
        debug_routes = _parse_bool(os.environ.get("DEBUG_ROUTES"), default=False)
        solver_time_limit_sec = _parse_int(
            os.environ.get("SOLVER_TIME_LIMIT_SEC"), 15, "SOLVER_TIME_LIMIT_SEC"
        )
        solver_seed = _parse_int(os.environ.get("SOLVER_SEED"), 42, "SOLVER_SEED")
        max_request_body_bytes = _parse_int(
            os.environ.get("MAX_REQUEST_BODY_BYTES"),
            2 * 1024 * 1024,
            "MAX_REQUEST_BODY_BYTES",
        )
        cognito_issuer = os.environ.get("COGNITO_ISSUER", "").strip()
        cognito_client_id = os.environ.get("COGNITO_CLIENT_ID", "").strip()
        table_name = os.environ.get("TABLE_NAME", "").strip()
        blueprints_bucket = os.environ.get("BLUEPRINTS_BUCKET", "").strip()
        guest_token_secret = os.environ.get("GUEST_TOKEN_SECRET", "local-dev-guest-token-secret")
        return cls(
            env=env,
            auth_mode=auth_mode,
            senior_age=senior_age,
            low_buffer_pct=low_buffer_pct,
            debug_routes=debug_routes,
            solver_time_limit_sec=solver_time_limit_sec,
            solver_seed=solver_seed,
            max_request_body_bytes=max_request_body_bytes,
            cognito_issuer=cognito_issuer,
            cognito_client_id=cognito_client_id,
            table_name=table_name,
            blueprints_bucket=blueprints_bucket,
            guest_token_secret=guest_token_secret,
        )


def get_settings() -> Settings:
    """Return validated settings from the current environment."""
    return Settings.from_env()
