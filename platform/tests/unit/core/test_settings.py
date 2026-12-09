import os

import pytest

from factory.core.settings import Settings, settings

ALIASES = (
    "GIT_URL",
    "GIT_ORG",
    "GIT_USERNAME",
    "GIT_PASSWORD",
    "ARGOCD_URL",
    "ARGOCD_TOKEN",
    "DATABASE_HOST",
    "DATABASE_PORT",
    "DATABASE_NAME",
    "DATABASE_USERNAME",
    "DATABASE_PASSWORD",
    "AWS_ENDPOINT_URL",
    "AWS_REGION",
    "OTEL_EXPORTER_OTLP_ENDPOINT",
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in [n for n in os.environ if n.upper().startswith("FACTORY_")] + list(ALIASES):
        monkeypatch.delenv(name, raising=False)
    settings.cache_clear()
    yield
    settings.cache_clear()


def test_defaults_describe_a_local_dev_api():
    config = Settings()

    assert (config.environment, config.tenant, config.role) == ("dev", "cj", "api")
    assert config.projects_file == "/etc/factory/projects.yaml"
    assert config.default_project == "demo-app"
    assert config.cors_origins == []
    assert (config.git_url, config.git_org) == ("", "factory")
    assert (config.database_port, config.database_name) == (5432, "factory")
    assert (config.aws_endpoint_url, config.aws_region) == ("", "us-east-1")
    assert (config.coding_max_attempts, config.poll_seconds) == (3, 10)
    assert config.sandbox_deadline_seconds == 1500
    assert config.emulator_account_id == ""


def test_factory_prefixed_variables_override_defaults(monkeypatch):
    monkeypatch.setenv("FACTORY_ENVIRONMENT", "prod")
    monkeypatch.setenv("FACTORY_ROLE", "worker-intake")
    monkeypatch.setenv("FACTORY_CODING_MAX_ATTEMPTS", "5")
    monkeypatch.setenv("FACTORY_POLL_SECONDS", "0.5")
    monkeypatch.setenv("FACTORY_CORS_ORIGINS", '["https://gui.test"]')
    monkeypatch.setenv("FACTORY_SOMETHING_UNKNOWN", "ignored")
    monkeypatch.setenv("FACTORY_EMULATOR_ACCOUNT_ID", "000000000000")

    config = Settings()

    assert (config.environment, config.role) == ("prod", "worker-intake")
    assert (config.coding_max_attempts, config.poll_seconds) == (5, 0.5)
    assert config.cors_origins == ["https://gui.test"]
    assert config.emulator_account_id == "000000000000"


def test_shared_infrastructure_variables_are_read_without_prefix(monkeypatch):
    monkeypatch.setenv("GIT_URL", "https://git.test")
    monkeypatch.setenv("ARGOCD_TOKEN", "t0ken")
    monkeypatch.setenv("DATABASE_PORT", "6543")
    monkeypatch.setenv("AWS_ENDPOINT_URL", "http://localhost:4566")
    monkeypatch.setenv("AWS_REGION", "eu-central-1")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel:4318")
    monkeypatch.setenv("FACTORY_GIT_URL", "https://prefixed.test")

    config = Settings()

    assert config.git_url == "https://git.test"
    assert config.argocd_token == "t0ken"
    assert config.database_port == 6543
    assert (config.aws_endpoint_url, config.aws_region) == (
        "http://localhost:4566",
        "eu-central-1",
    )
    assert config.otlp_endpoint == "http://otel:4318"


def test_settings_are_read_once_per_process(monkeypatch):
    monkeypatch.setenv("FACTORY_TENANT", "first")
    first = settings()
    monkeypatch.setenv("FACTORY_TENANT", "second")

    assert settings() is first
    assert settings().tenant == "first"
