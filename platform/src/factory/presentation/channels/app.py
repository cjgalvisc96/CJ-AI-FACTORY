"""Channel adapters: the internet-facing ingress for chat, mail and alert webhooks. They only
normalise and publish; the shared secret keeps strangers from filling the intake queue."""

import hmac
from typing import Annotated, Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

from factory.contexts.channels.application.service import ChannelService
from factory.contexts.shared.domain.errors import DomainError, ForbiddenError, NotFoundError


def create_app(service: ChannelService, shared_secret: str) -> FastAPI:
    app = FastAPI(title="CJ AI Factory channel adapters", docs_url=None, openapi_url=None)

    def check(secret: str | None) -> None:
        if not shared_secret or not secret or not hmac.compare_digest(secret, shared_secret):
            raise ForbiddenError("missing or wrong channel secret")

    def handshake(channel: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        # Slack's URL verification handshake carries no message.
        if channel == "slack" and payload.get("type") == "url_verification":
            return {"challenge": payload.get("challenge")}
        return None

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, error: DomainError) -> JSONResponse:
        status = (
            403
            if isinstance(error, ForbiddenError)
            else 404
            if isinstance(error, NotFoundError)
            else 422
        )
        return JSONResponse(
            {"error": type(error).__name__, "message": str(error)}, status_code=status
        )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/channels/alertmanager")
    def alertmanager(
        payload: dict[str, Any],
        x_factory_secret: Annotated[str | None, Header()] = None,
        authorization: Annotated[str | None, Header()] = None,
    ) -> dict[str, int]:
        # Alertmanager cannot send custom headers, only bearer credentials.
        bearer = (
            authorization[7:]
            if authorization and authorization.lower().startswith("bearer ")
            else None
        )
        check(x_factory_secret or bearer)
        return {"accepted": service.alerts(payload)}

    @app.post("/channels/{channel}", status_code=202)
    def ingest(
        channel: str,
        payload: dict[str, Any],
        x_factory_secret: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        check(x_factory_secret)
        return handshake(channel, payload) or {"id": service.ingest(channel, payload)}

    @app.post("/channels/{channel}/messages", status_code=202)
    def observe(
        channel: str,
        payload: dict[str, Any],
        x_factory_secret: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        check(x_factory_secret)
        return handshake(channel, payload) or {"id": service.observe(channel, payload)}

    @app.post("/channels/{channel}/recordings", status_code=202)
    def recording(
        channel: str,
        payload: dict[str, Any],
        x_factory_secret: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        check(x_factory_secret)
        return {"id": service.recording(channel, payload)}

    return app
