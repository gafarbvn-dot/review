"""Brief section 14: production startup must refuse insecure development authentication."""

import pytest
from pydantic import ValidationError

from gbo_api.config import AuthMode, Environment, InsecureConfigurationError, Settings
from gbo_api.main import create_app

OIDC = {"oidc_issuer": "https://idp.example.test", "oidc_audience": "gbo-ip-api"}


def test_default_environment_is_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GBO_ENV", raising=False)
    settings = Settings(_env_file=None, **OIDC)  # type: ignore[call-arg]
    assert settings.env is Environment.production
    assert settings.auth_mode is AuthMode.oidc


@pytest.mark.parametrize("env", ["production", "staging"])
def test_dev_auth_refused_in_protected_environments(env: str) -> None:
    with pytest.raises(InsecureConfigurationError):
        Settings(_env_file=None, env=env, auth_mode="dev")  # type: ignore[call-arg]


def test_production_app_factory_refuses_dev_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GBO_ENV", "production")
    monkeypatch.setenv("GBO_AUTH_MODE", "dev")
    with pytest.raises(InsecureConfigurationError):
        create_app()


@pytest.mark.parametrize("env", ["development", "test"])
def test_dev_auth_allowed_locally(env: str) -> None:
    settings = Settings(_env_file=None, env=env, auth_mode="dev")  # type: ignore[call-arg]
    assert settings.auth_mode is AuthMode.dev


def test_oidc_requires_issuer_and_audience() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, env="production", auth_mode="oidc")  # type: ignore[call-arg]


def test_none_algorithm_rejected() -> None:
    with pytest.raises(InsecureConfigurationError):
        Settings(_env_file=None, oidc_algorithms="RS256,none", **OIDC)  # type: ignore[call-arg]
