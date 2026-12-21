import logging
import os
from contextlib import contextmanager
from datetime import date
from secrets import token_urlsafe
from time import time
from typing import TYPE_CHECKING, Annotated

import uvicorn
from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, field_validator

import opa
from telemetry import trace_request
from cas import Approval, Authority
from cas.models import (
    ASSIGNMENTS, Confirmation, Consent, Decision, Exchange, Failure, Input,
    Introspection, Login, Registration, Text, Verification, require,
)

if TYPE_CHECKING:
    from bank import Ledger


class Dates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date_from: date = date.min
    date_to: date = date.max

    @field_validator("date_from", "date_to", mode="before")
    @classmethod
    def calendar_date(cls, value):
        if isinstance(value, str) and date.fromisoformat(value).isoformat() != value:
            raise ValueError("Usa AAAA-MM-DD")
        return value


class NotificationLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_id: Text
    request_id: Text | None = None


async def validate_request(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if request.method == "GET" and await request.body():
        raise Failure("invalid_input", 422)
    query = request.query_params
    if query and (request.method != "GET" or len(query) != len(query.multi_items())):
        raise Failure("invalid_input", 422)
    for name in ("authorization", "x-service-authorization", "x-consent-ref", "x-attention-id"):
        if len(request.headers.getlist(name)) > 1:
            raise Failure("invalid_input", 422)
    if "x-consent-ref" in request.headers:
        require(request.url.path in ("/cas/introspect", "/cas/exchange", "/opa/decision"))


def port() -> int:
    value = int(os.getenv("FRAUD_MOCKS_PORT", "8300"))
    if not 1 <= value <= 65535:
        raise RuntimeError("FRAUD_MOCKS_PORT fuera de rango")
    return value


def create_app(*, advisor: str = "A01", security_only: bool = False,
               ledger: "Ledger | None" = None) -> FastAPI:
    if os.getenv("APP_PROFILE", "local") not in ("local", "test"):
        raise RuntimeError("Los simuladores solo admiten local y test")
    cas = Authority(ASSIGNMENTS[advisor], port())
    app = FastAPI(
        openapi_url=None, redirect_slashes=False, dependencies=[Depends(validate_request)]
    )
    app.middleware("http")(trace_request)

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(Failure)
    async def failure(request: Request, exc: Exception):
        error = exc if isinstance(exc, Failure) else Failure("invalid_input", 422)
        return JSONResponse(
            {"code": error.code}, status_code=error.status, headers={"Cache-Control": "no-store"}
        )

    @contextmanager
    def access(request: Request, *callers: str, scope: str | None = None, tool: str | None = None,
               channel: bool = False):
        headers = request.headers
        caller = cas.service(headers.get("x-service-authorization", ""), callers or ("server",))
        with cas.access(headers.get("authorization", ""), scope, tool, channel=channel) as (token, session):
            if caller == "host":
                require(token.application == "host")
            require(headers.get("x-attention-id", token.attention_id) == token.attention_id)
            yield token, session

    @app.post("/cas/login")
    def login(request: Request, data: Login):
        cas.service(request.headers.get("x-service-authorization", ""), ("host",))
        return cas.login(data)

    if not cas.advisor_regression:
        @app.post("/cas/inspector")
        def inspector(request: Request, data: Login):
            require(not {"origin", "authorization", "x-service-authorization"} & set(request.headers))
            return cas.login(data, "inspector")

    @app.post("/cas/exchange/mcp")
    def exchange_channel(request: Request, data: Input = Input()):
        with access(request, "host", channel=True) as (token, session):
            return cas.mcp_token(token.sid, session, token.exp)

    @app.post("/cas/introspect")
    def introspect(request: Request, data: Introspection = Introspection()):
        with access(request, "host", "gateway", "server") as (token, session):
            require(data.attention_id is None or data.attention_id == session.account.attention)
            ref = request.headers.get("x-consent-ref")
            if ref is not None or data.pair:
                require(data.attention_id == session.account.attention and token.purpose == "session")
                require("claims:create" in token.scope.split())
                session.check_consent(ref, data.pair)
            return {
                "active": True, "sub": token.sub, "sid": token.sid, "attention_id": token.attention_id,
            }

    @app.post("/cas/logout")
    def logout(request: Request, data: Input = Input()):
        with access(request, "host") as (token, session):
            require(token.purpose == "session")
            cas.logout(token)
            return {"active": False}

    def validate_operation(data: Decision | Exchange):
        if cas.advisor_regression:
            return
        if data.claim_id is not None or (isinstance(data, Decision) and "application" not in data.model_fields_set):
            raise Failure("invalid_input", 422)

    @app.post("/opa/decision")
    def decide(request: Request, data: Decision):
        validate_operation(data)
        with access(request, "gateway") as (token, session):
            ref = request.headers.get("x-consent-ref")
            try:
                opa.authorize(data, token, session.account, bank, ref)
                if data.action == "call" and data.tool == "create_claim":
                    session.check_consent(ref, data.pair)
            except Failure:
                request.state.decision = "hidden" if data.action == "list" else "denied"
                return {"allow": False}
            return {"allow": True}

    if security_only:
        bank = None
        return app

    import payments
    from foundry import SummaryRequest, load_scenarios
    from bank import Ledger, Transaction

    bank = ledger if ledger is not None else Ledger()
    scenarios = load_scenarios()

    @app.get("/foundry/scenarios")
    def conversation_scenarios(query: Annotated[Input, Query()]):
        return scenarios

    @app.post("/foundry/summary")
    def summarize(data: SummaryRequest):
        return data.answer()

    @app.post("/cas/context")
    def security_context(request: Request, data: Introspection):
        with access(request) as (token, session):
            require(token.purpose == "session" and data.attention_id == session.account.attention)
            require(data.pair is None or bank.owns(session.account, data.pair))
            return {
                "sub": token.sub, "sid": token.sid, "attention_id": token.attention_id,
                "products": sorted(bank.products(session.account)),
            }

    @app.post("/cas/consents")
    def consent(request: Request, data: Consent):
        with access(request, "host") as (token, session):
            require(token.purpose == "session" and "claims:create" in token.scope.split())
            require(data.attention_id == session.account.attention and bank.owns(session.account, data.pair))
            ref = token_urlsafe()
            session.consents[ref] = data.pair, min(int(time()) + 120, token.exp)
            return {"consent_ref": ref}

    @app.post("/cas/exchange")
    def exchange(request: Request, data: Exchange):
        validate_operation(data)
        with access(request) as (token, session):
            ref = request.headers.get("x-consent-ref")
            rule = opa.authorize(data, token, session.account, bank, ref)
            require(data.scope in rule.delegated)
            require(data.audience == cas.origin + "/" + data.scope.split(":")[0])
            expires = min(int(time()) + 30, token.exp)
            fields = data.model_dump(include={"tool", "claim_id", "pair"}, exclude_none=True)
            if data.tool == "create_claim":
                expires = min(expires, session.check_consent(ref, data.pair))
                fields["consent_ref"] = ref
            if token.purpose == "confirmation":
                if data.scope == "bank:reverse" and session.approval(token).used:
                    raise Failure("claim_not_reversible", 409)
                fields.update(token.binding(), approval_ref=token.approval_ref)
            return cas.issue(
                session, token.sid, data.scope, token.purpose, expires, audience=data.audience, **fields
            )

    @app.get("/bank/transactions")
    def transactions(request: Request, dates: Annotated[Dates, Query()]) -> dict[str, list[Transaction]]:
        with access(request, scope="bank:read") as (token, session):
            return {"transactions": bank.transactions(
                session.account, dates.date_from, dates.date_to, token.pair
            )}

    @app.post("/payments/verify")
    def verify(request: Request, data: Verification):
        with access(request, scope="payments:verify") as (token, session):
            require(token.pair == data.pair and bank.owns(session.account, data.pair))
            evidence = payments.verify(data.pair)
            if evidence is None:
                raise Failure("upstream_unavailable", 503)
            return evidence.result()

    @app.post("/bank/claims")
    def register(request: Request, data: Registration):
        with access(request, scope="bank:claims:create") as (token, session):
            require(token.pair == data.pair)
            session.check_consent(token.consent_ref, data.pair)
            return bank.register(session.account, data, confirmed_only=session.role != "advisor")

    if not cas.advisor_regression:
        return app

    from messages import Messages, Notification

    messages = Messages()

    @app.post("/cas/confirmations")
    def confirm(request: Request, data: Confirmation):
        with access(request, "host") as (token, session):
            require(token.purpose == "session" and data.attention_id == session.account.attention)
            require(token.role == "advisor")
            binding = bank.binding(bank.claim(session.account, data.claim_id))
            ref = token_urlsafe()
            expires = min(int(time()) + 60, token.exp)
            session.approvals[ref] = Approval(binding, expires)
            return cas.issue(
                session, token.sid, "transactions:reverse", "confirmation", expires, approval_ref=ref, **binding
            )

    @app.post("/bank/claims/{claim_id}/reversal")
    def reverse(request: Request, claim_id: str, data: Input = Input()):
        with access(request, scope="bank:reverse") as (token, session):
            require(claim_id == token.claim_id)
            claim = bank.claim(session.account, claim_id)
            grant = session.approval(token)
            receipt = bank.reverse(claim, grant.binding, grant.used)
            grant.used = True
            return receipt

    @app.get("/bank/claims/{claim_id}/reversal")
    def receipt(request: Request, claim_id: str, query: Annotated[Input, Query()]):
        with access(request, scope="bank:claims:read", tool="reverse_transaction") as (token, session):
            require(claim_id == token.claim_id)
            receipt = bank.claim(session.account, claim_id).receipt
            if not receipt:
                raise Failure("not_found", 404)
            return receipt

    @app.get("/bank/claims/{claim_id}/notification-context")
    def context(request: Request, claim_id: str, query: Annotated[Input, Query()]):
        with access(request, scope="bank:claims:read", tool="notify_customer") as (token, session):
            require(claim_id == token.claim_id)
            return bank.notification_context(bank.claim(session.account, claim_id))

    @app.post("/messages/notifications")
    def send(request: Request, data: Notification):
        with access(request, scope="messages:send") as (token, session):
            require(data.claim_id == token.claim_id)
            return messages.send(data, bank.notification_context(bank.claim(session.account, data.claim_id)))

    @app.get("/messages/notifications")
    def lookup(request: Request, query: Annotated[NotificationLookup, Query()]):
        with access(request, scope="messages:read") as (token, session):
            require(query.claim_id == token.claim_id)
            bank.claim(session.account, query.claim_id)
            return messages.find(query.claim_id, query.request_id)

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(), host="127.0.0.1", port=port(), workers=1, access_log=False)
