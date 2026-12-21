import logging
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
import uvicorn
from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.exceptions import HTTPException

from mcp_host.features.duplicate_charge.agent import build_agent
from mcp_host.features.duplicate_charge.handler import ActiveClaims, CaseBook
from mcp_host.settings import Settings, load_settings
from mcp_host.shared.errors import Failure
from mcp_host.shared.mcp_client.client import Gateway
from mcp_host.shared.security.cas import CAS
from mcp_host.shared.security.sessions import Session, Sessions
from mcp_host.shared.tracing import host_failure, propagate, service_call, trace_chat

COOKIE = "channel_session"
UI_DIRECTORY = Path(__file__).parent / "features" / "duplicate_charge" / "ui"
ASSET_TYPES = {
    "app.js": "text/javascript",
    "api.js": "text/javascript",
    "chat.js": "text/javascript",
    "traces.js": "text/javascript",
    "traces.css": "text/css",
    "scenarios.js": "text/javascript",
    "advisor.js": "text/javascript",
    "styles.css": "text/css",
    "mark.svg": "image/svg+xml",
    "cards.svg": "image/svg+xml",
}
UI_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "img-src 'self'; connect-src 'self'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
PUBLIC_FIELDS = {
    "conversation_id": True,
    "message": True,
    "examples": True,
    "proposal_id": True,
    "result": {"claim_id", "reversal_id", "amount", "currency"},
}
Text = Annotated[str, Field(pattern=r"\S")]


class Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class Login(Input):
    username: Text
    password: Text = Field(repr=False)


class Message(Input):
    text: Text
    conversation_id: Text | None = None

    @model_validator(mode="after")
    def reject_null_id(self):
        if "conversation_id" in self.model_fields_set and self.conversation_id is None:
            raise ValueError("Omit conversation_id to start a conversation")
        return self


class Consent(Input):
    conversation_id: Text
    proposal_id: Text
    accepted: bool


def build_sessions(settings: Settings, http: httpx.AsyncClient) -> Sessions:
    mocks = os.environ["FRAUD_HOST_MOCKS_TOKEN"]
    gateway = os.environ["FRAUD_HOST_GATEWAY_TOKEN"]
    if mocks == gateway or not all(re.fullmatch(r"[!-~]+", t) for t in (mocks, gateway)):
        raise ValueError("Two distinct service credentials required")

    cas = CAS(http, str(settings.security.cas_url), mocks)
    tools = Gateway(settings.mcp, gateway)
    agent = build_agent(settings.llm, http)
    claims = ActiveClaims()
    return Sessions(cas, lambda identity: CaseBook(identity, cas, tools, agent, claims))


def read_ui_file(relative_path: str, media_type: str) -> Response:
    path = UI_DIRECTORY.resolve() / relative_path
    try:
        if path.resolve() != path or not path.is_file():
            raise Failure("not_found")
        content = path.read_bytes()
    except OSError as exc:
        raise Failure("not_found") from exc
    return Response(content, media_type=media_type, headers=UI_HEADERS)


def create_app(settings: Settings | None = None, *, sessions: Sessions | None = None) -> FastAPI:
    settings = settings or load_settings()
    secure = settings.profile == "prod"
    host = settings.http.host
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    if settings.http.port != (443 if secure else 80):
        host = f"{host}:{settings.http.port}"
    origin = f"{'https' if secure else 'http'}://{host}"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(
            timeout=settings.mcp.timeout_seconds, trust_env=False,
            event_hooks={"request": [propagate], "response": [service_call]},
        ) as http:
            app.state.sessions = sessions or build_sessions(settings, http)
            try:
                yield
            finally:
                await app.state.sessions.close()

    async def validate_request(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        ui_request = request.scope.get("endpoint") in (index, asset)
        if request.method == "GET" and not ui_request and COOKIE not in request.cookies:
            raise Failure("invalid_credentials")
        if request.headers.getlist("host") != [host]:
            raise Failure("csrf_failed")
        origins = request.headers.getlist("origin")
        if (request.method != "GET" or origins) and origins != [origin]:
            raise Failure("csrf_failed")
        if ui_request:
            path = request.scope["path"].encode()
            if request.scope.get("raw_path", path) != path:
                raise Failure("not_found")
            if request.scope["query_string"]:
                raise Failure("invalid_input")
        if request.query_params or (request.method == "GET" and await request.body()):
            raise Failure("invalid_input")

    app = FastAPI(
        lifespan=lifespan, openapi_url=None, redirect_slashes=False,
        dependencies=[Depends(validate_request)],
    )
    if not secure:
        app.middleware("http")(trace_chat)

    def clear_cookie(response: Response) -> None:
        response.delete_cookie(COOKIE, httponly=True, secure=secure, samesite="strict")

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(HTTPException)
    @app.exception_handler(Failure)
    async def failure(request: Request, exc: Exception):
        if isinstance(exc, HTTPException) and exc.status_code == 404:
            exc = Failure("not_found")
        error = exc if isinstance(exc, Failure) else Failure("invalid_input")
        host_failure(error)
        response = JSONResponse(
            {"code": error.code}, status_code=error.status, headers={"Cache-Control": "no-store"}
        )
        if getattr(request.state, "logging_out", False):
            clear_cookie(response)
        return response

    async def current(request: Request) -> Session:
        session = app.state.sessions.get(request.cookies.get(COOKIE, ""))
        if request.method != "GET":
            tokens = request.headers.getlist("x-csrf-token")
            session.require_csrf(tokens[0] if len(tokens) == 1 else "")
        return session

    Current = Annotated[Session, Depends(current)]

    async def empty(request: Request):
        body = await request.body()
        if body and not re.fullmatch(rb"\s*\{\s*\}\s*", body):
            raise Failure("invalid_input")

    @app.get("/")
    def index() -> Response:
        return read_ui_file("index.html", "text/html")

    @app.get("/assets/{filename}")
    def asset(filename: str) -> Response:
        media_type = ASSET_TYPES.get(filename)
        if media_type is None:
            raise Failure("not_found")
        return read_ui_file(f"assets/{filename}", media_type)

    @app.post("/api/session")
    async def login(data: Login, response: Response) -> dict:
        if settings.profile != "test" and data.username == "asesor":
            raise Failure("invalid_credentials")
        session = await app.state.sessions.login(data.username, data.password)
        response.set_cookie(
            COOKIE, session.key, max_age=int(session.expires_at - time.monotonic()),
            httponly=True, secure=secure, samesite="strict",
        )
        if not session.identity.advisor:
            return {"customer_id": session.identity.subject, "csrf_token": session.csrf}
        return {
            "advisor_id": session.identity.subject,
            "attention_id": session.identity.attention_id,
            "csrf_token": session.csrf,
        }

    @app.get("/api/chat/examples")
    async def examples(session: Current) -> dict:
        async with app.state.sessions.authorized(session) as book:
            catalog = await book.agent.scenarios()
            return {"messages": catalog.messages if catalog else []}

    @app.post("/api/chat/messages", response_model_include=PUBLIC_FIELDS)
    async def message(data: Message, session: Current) -> dict:
        async with app.state.sessions.authorized(session) as book:
            return await book.message(data.text, data.conversation_id)

    @app.post("/api/chat/consent", response_model_include=PUBLIC_FIELDS)
    async def consent(data: Consent, session: Current) -> dict:
        async with app.state.sessions.authorized(session) as book:
            return await book.consent(data.conversation_id, data.proposal_id, data.accepted)

    if settings.profile == "test":
        async def advisor(session: Current) -> Session:
            if not session.identity.advisor:
                raise Failure("forbidden")
            return session

        Advisor = Annotated[Session, Depends(advisor)]

        @app.get("/api/advisor/cases/{conversation_id}")
        async def panel(conversation_id: str, session: Advisor) -> dict:
            async with app.state.sessions.authorized(session) as book:
                return book.panel(conversation_id)

        @app.post("/api/advisor/claims/{claim_id}/confirm", dependencies=[Depends(empty)])
        async def confirm(claim_id: str, session: Advisor) -> dict:
            async with app.state.sessions.authorized(session) as book:
                return await book.confirm(claim_id)

        @app.post("/api/advisor/claims/{claim_id}/defer", dependencies=[Depends(empty)])
        async def defer(claim_id: str, session: Advisor) -> dict:
            async with app.state.sessions.authorized(session) as book:
                return await book.defer(claim_id)

    @app.delete("/api/session", status_code=204, dependencies=[Depends(empty)])
    async def logout(request: Request, session: Current, response: Response):
        request.state.logging_out = True
        await app.state.sessions.logout(session)
        clear_cookie(response)

    return app


if __name__ == "__main__":
    config = load_settings()
    logging.basicConfig(level=config.logging.level)
    for name in ("httpx", "httpcore", "mcp", "fastmcp"):
        logging.getLogger(name).setLevel(logging.WARNING)
    uvicorn.run(
        create_app(config), host=config.http.host, port=config.http.port,
        log_level=config.logging.level.lower(), proxy_headers=False, access_log=False,
    )
