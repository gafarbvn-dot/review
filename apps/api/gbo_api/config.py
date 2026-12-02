"""Application settings, read from GBO_* environment variables.

Safety defaults: if GBO_ENV is not set the app assumes **production**, and the
development authentication mode is refused in staging and production.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Environment(StrEnum):
    development = "development"
    test = "test"
    staging = "staging"
    production = "production"


class AuthMode(StrEnum):
    oidc = "oidc"
    dev = "dev"


class InsecureConfigurationError(RuntimeError):
    """Raised when a configuration would weaken security in a protected environment."""


def _csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GBO_", env_file=".env", extra="ignore")

    env: Environment = Environment.production
    app_version: str = "0.1.0"
    database_url: str = "postgresql+psycopg://gbo:gbo@localhost:5432/gbo_ip"
    migrations_path: Path = REPO_ROOT / "database" / "migrations"

    auth_mode: AuthMode = AuthMode.oidc
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    oidc_algorithms: str = "RS256"
    # Roles that require an MFA-authenticated token (OIDC `amr` claim).
    mfa_required_roles: str = "super_admin,finance"
    mfa_amr_values: str = "mfa,otp,hwk"

    idempotency_ttl_hours: int = 24
    log_level: str = "INFO"
    log_json: bool = True

    @property
    def oidc_algorithm_list(self) -> tuple[str, ...]:
        return _csv(self.oidc_algorithms)

    @property
    def mfa_required_role_set(self) -> frozenset[str]:
        return frozenset(_csv(self.mfa_required_roles))

    @property
    def mfa_amr_value_set(self) -> frozenset[str]:
        return frozenset(_csv(self.mfa_amr_values))

    @property
    def is_protected_env(self) -> bool:
        return self.env in (Environment.staging, Environment.production)

    @model_validator(mode="after")
    def _validate_security(self) -> Settings:
        if self.auth_mode is AuthMode.dev and self.is_protected_env:
            raise InsecureConfigurationError(
                f"GBO_AUTH_MODE=dev is not allowed when GBO_ENV={self.env.value}. "
                "Development authentication may only run in development or test."
            )
        if self.auth_mode is AuthMode.oidc and not (self.oidc_issuer and self.oidc_audience):
            raise ValueError("GBO_AUTH_MODE=oidc requires GBO_OIDC_ISSUER and GBO_OIDC_AUDIENCE.")
        if self.auth_mode is AuthMode.oidc and "none" in {
            a.lower() for a in self.oidc_algorithm_list
        }:
            raise InsecureConfigurationError("The 'none' JWT algorithm is not permitted.")
        return self
