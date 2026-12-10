import uvicorn

from factory.core import logging as factory_logging
from factory.core import telemetry
from factory.core.container import Container
from factory.core.settings import settings
from factory.presentation.api.app import create_app
from factory.presentation.api.deps import ApiDeps


def build():  # type: ignore[no-untyped-def]
    s = settings()
    factory_logging.configure(s.log_level)
    c = Container(s)
    queues = c.parameters["messaging"]["queues"]
    app = create_app(
        ApiDeps(
            tenant=s.tenant,
            environment=s.environment,
            use_cases=c.use_cases,
            governance=c.governance,
            policy=c.policy,
            projects=c.projects,
            ledger=c.ledger,
            findings=c.findings,
            integrations=c.integrations,
            workflows=c.workflows,
            authenticate=c.identity.authenticate,
            login=c.identity.login,
            token_totals=c.metrics.token_totals,
            usage_by_request=c.metrics.usage_by_request,
            model_prices=c.parameters["llm"].get("prices") or {},
            queue_depths=lambda: {name: c.queue(name).depth() for name in queues},
            cors_origins=tuple(s.cors_origins),
            channels_url=s.channels_url.rstrip("/"),
        )
    )
    telemetry.configure("factory-api", s.otlp_endpoint, app)
    return app


def main() -> None:
    uvicorn.run(build(), host="0.0.0.0", port=8080, log_config=None)
