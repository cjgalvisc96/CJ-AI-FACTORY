from functools import cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Process configuration. Resource names are not here: they are discovered from the
    parameters Terragrunt publishes under /factory/<environment>/."""

    model_config = SettingsConfigDict(env_prefix="FACTORY_", extra="ignore")

    environment: str = "dev"
    tenant: str = "cj"
    role: str = "api"
    projects_file: str = "/etc/factory/projects.yaml"
    default_project: str = "demo-app"
    log_level: str = "INFO"
    metrics_port: int = 9090
    cors_origins: list[str] = []
    gui_url: str = ""
    channels_url: str = ""
    integration_secrets_prefix: str = "factory-integrations/dev"
    # emulator only: lets workflows reach in-cluster systems such as the local Git server
    integrations_allow_private_addresses: bool = False

    git_url: str = Field("", validation_alias="GIT_URL")
    git_org: str = Field("factory", validation_alias="GIT_ORG")
    git_username: str = Field("", validation_alias="GIT_USERNAME")
    git_password: str = Field("", validation_alias="GIT_PASSWORD")
    tickets_url: str = Field("", validation_alias="TICKETS_URL")
    tickets_token: str = Field("", validation_alias="TICKETS_TOKEN")
    argocd_url: str = Field("", validation_alias="ARGOCD_URL")
    argocd_token: str = Field("", validation_alias="ARGOCD_TOKEN")

    database_host: str = Field("", validation_alias="DATABASE_HOST")
    database_port: int = Field(5432, validation_alias="DATABASE_PORT")
    database_name: str = Field("factory", validation_alias="DATABASE_NAME")
    database_username: str = Field("", validation_alias="DATABASE_USERNAME")
    database_password: str = Field("", validation_alias="DATABASE_PASSWORD")

    sandbox_namespace: str = "sandboxes"
    sandbox_image: str = ""
    sandbox_service_account: str = "sandbox"
    sandbox_deadline_seconds: int = 1500
    coding_max_attempts: int = 3
    poll_seconds: float = 10

    aws_endpoint_url: str = Field("", validation_alias="AWS_ENDPOINT_URL")
    aws_region: str = Field("us-east-1", validation_alias="AWS_REGION")
    otlp_endpoint: str = Field("", validation_alias="OTEL_EXPORTER_OTLP_ENDPOINT")


@cache
def settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue] - fields are filled from the environment
