import asyncio
import json
import os
import sys
import time
from pathlib import Path
from secrets import token_urlsafe

import httpx
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key

from mcp_gateway.main import create_app


pytestmark = pytest.mark.asyncio
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))

from advisor import contracts

MCP = contracts.http()["mcp"]
CATALOG = contracts.catalog()
CALLS = contracts.calls()
APPROVAL = {
    "purpose": "confirmation", "scope": "transactions:reverse", "approval_ref": "approval",
    "claim_id": "REC-0001", "attention_id": "ATT-01", "transaction_id": "MOV-1007",
    "amount": "899.00", "currency": "PEN",
}


@pytest.fixture(scope="module")
def signing_key():
    return generate_private_key(public_exponent=65537, key_size=2048)


class Services:
    def __init__(self, key):
        self.key = key
        self.host, self.mocks, self.server = (token_urlsafe() for _ in range(3))
        self.introspection = {"active": True, "sub": "A01", "sid": "S1", "attention_id": "ATT-01"}
        self.calls = []
        self.opa = []
        self.cas = []
        self.denied = set()
        self.outage = None
        self.decision = None
        self.events = None

    def bearer(self, **changes):
        now = int(time.time())
        claims = {
            "iss": "http://127.0.0.1:8300/cas", "aud": MCP["audience"], "sub": "A01",
            "role": "advisor", "sid": "S1", "jti": token_urlsafe(), "purpose": "session",
            "iat": now, "exp": now + 60,
            "scope": "tools:list transactions:read payments:verify cases:summarize "
                     "claims:create notifications:send",
            **changes,
        }
        return "Bearer " + jwt.encode(claims, self.key, algorithm="RS256")

    def handle(self, request):
        path = request.url.path
        data = json.loads(request.content or "{}")
        if path in ("/cas/introspect", "/opa/decision"):
            assert request.headers["x-service-authorization"] == self.mocks
            if path == self.outage:
                raise httpx.ConnectError("offline")
            if path == "/cas/introspect":
                self.cas.append((request.headers, data))
                if request.headers.get("x-consent-ref") == "expired":
                    return httpx.Response(403, json={"code": "consent_required"})
                return httpx.Response(200, json=self.introspection)
            self.opa.append((request.headers, data))
            decision = self.decision or {"allow": data["tool"] not in self.denied}
            return httpx.Response(200, json=decision)
        assert str(request.url) == "http://127.0.0.1:8200/mcp"
        assert request.headers["x-service-authorization"] == self.server
        self.calls.append((request.headers, data))
        if request.method == "GET":
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=self.events)
        if request.method == "DELETE":
            return httpx.Response(204)
        if data["method"].startswith("notifications/"):
            return httpx.Response(202)
        headers = {"x-internal": "private", "set-cookie": "ignored=yes"}
        if data["method"] == "initialize":
            headers["mcp-session-id"] = token_urlsafe()
            result = {"protocolVersion": "2025-11-25", "capabilities": {
                "tools": {"listChanged": True}, "logging": {}, "prompts": {}, "resources": {},
            }}
        elif data["method"] == "tools/list":
            result = {"tools": CATALOG + [{"name": "extra"}], "nextCursor": "next"}
        else:
            result = {"content": []}
        return httpx.Response(200, headers=headers, json={
            "jsonrpc": "2.0", "id": data["id"], "result": result
        })


@pytest.fixture
def services(monkeypatch, tmp_path, signing_key):
    for name in list(os.environ):
        if name.startswith("GATEWAY_") or name == "FRAUD_MCP_AUDIENCE":
            monkeypatch.delenv(name)
    env = Services(signing_key)
    public = tmp_path / "public.pem"
    public.write_bytes(signing_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ))
    monkeypatch.setenv("APP_PROFILE", "test")
    monkeypatch.setenv("GATEWAY_SECURITY__PUBLICATION_FILE", str(contracts.HERE / "publication.yaml"))
    monkeypatch.setenv("FRAUD_PUBLIC_KEY_FILE", str(public))
    monkeypatch.setenv("FRAUD_HOST_GATEWAY_TOKEN", env.host)
    monkeypatch.setenv("FRAUD_GATEWAY_SERVER_TOKEN", env.server)
    monkeypatch.setenv("FRAUD_GATEWAY_MOCKS_TOKEN", env.mocks)
    return env


def rpc(method, **params):
    return {"jsonrpc": "2.0", "id": "rpc-7", "method": method, "params": params}


def call(name="get_transactions", **arguments):
    return rpc("tools/call", name=name, arguments=arguments)


async def initialize(client):
    response = await client.post("/tools", json=rpc("initialize", protocolVersion="2025-11-25"))
    assert response.status_code == 200
    assert response.json()["result"]["protocolVersion"] == "2025-11-25"
    client.headers["mcp-session-id"] = response.headers["mcp-session-id"]
    client.headers["mcp-protocol-version"] = "2025-11-25"
    return response.json()["result"]


@pytest_asyncio.fixture
async def client(services):
    app = create_app(transport=httpx.MockTransport(services.handle))
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        base_url="http://127.0.0.1:8100", transport=httpx.ASGITransport(app=app),
        headers={
            "authorization": services.bearer(), "x-service-authorization": services.host,
            "x-attention-id": "ATT-01", "accept": "application/json, text/event-stream",
        },
    ) as client:
        await initialize(client)
        services.calls.clear()
        yield client


async def test_gateway_does_not_invite_inspector_to_set_an_unsupported_log_level(client):
    del client.headers["mcp-session-id"]
    result = await initialize(client)
    assert result["capabilities"] == {"tools": {"listChanged": True}}


async def test_filtered_page_preserves_schema_cursor_session_and_ids(client, services):
    services.denied.add("verify_payment")
    body = rpc("tools/list", cursor="current", _meta={"progressToken": 7})
    response = await client.post("/tools", json=body, headers={
        "x-role": "admin", "x-advisor-id": "A02", "x-forwarded-for": "spoof",
        "cookie": "bad=1", "origin": "http://127.0.0.1:8000",
    })
    visible = [t for t in CATALOG if t["name"] not in {"reverse_transaction", "verify_payment"}]
    assert response.json() == {
        "jsonrpc": "2.0", "id": "rpc-7", "result": {"tools": visible, "nextCursor": "next"}
    }
    assert len(services.opa) == 6
    assert all(data["action"] == "list" for _, data in services.opa)
    assert not {"x-internal", "set-cookie"} & response.headers.keys()
    headers, forwarded = services.calls[0]
    assert forwarded == body
    assert headers["mcp-session-id"] == client.headers["mcp-session-id"]
    assert headers["mcp-protocol-version"] == "2025-11-25"
    assert not {"x-role", "x-advisor-id", "x-forwarded-for", "cookie", "origin"} & headers.keys()


async def test_catalog_and_every_authorized_call(client, services):
    page = (await client.post("/tools", json=rpc("tools/list"))).json()
    assert page["result"]["tools"] == [t for t in CATALOG if t["name"] != "reverse_transaction"]
    for name, examples in CALLS.items():
        if name == "reverse_transaction":
            continue
        headers = {"x-consent-ref": "accepted"} if name == "create_claim" else {}
        for example in examples:
            if example.get("attention_id") != "ATT-01":
                continue
            body = call(name, **example["input"])
            response = await client.post("/tools", json=body, headers=headers)
            assert response.json()["result"] == {"content": []}
            assert services.calls[-1][1] == body
            assert services.opa[-1][1]["tool"] == name
            if headers:
                for history in (services.cas, services.opa, services.calls):
                    assert history[-1][0]["x-consent-ref"] == "accepted"
                assert services.cas[-1][1] == {
                    "attention_id": "ATT-01", "pair": example["input"]["pair"]
                }
    assert len(services.calls) == 7
    decision, = [route for route in contracts.http()["services"] if route["path"] == "/opa/decision"]
    required = set(decision["required"])
    for _, data in services.opa:
        assert data["application"] == "host"
        assert required <= data.keys() <= required | set(decision["optional"])


@pytest.mark.parametrize("application", ["host", "inspector"])
async def test_authenticated_application_is_sent_for_list_and_call(client, services, application):
    del client.headers["mcp-session-id"]
    if application == "inspector":
        del client.headers["x-service-authorization"]
    client.headers["authorization"] = services.bearer(
        application=application, role="customer_read", attention_id="ATT-01", scope="tools:list transactions:read",
    )
    await initialize(client)
    await client.post("/tools", json=rpc("tools/list"))
    await client.post("/tools", json=call())
    assert [data for _, data in services.opa if data["tool"] == "get_transactions"] == [
        {"attention_id": "ATT-01", "tool": "get_transactions", "action": action, "application": application}
        for action in ("list", "call")
    ]


@pytest.mark.parametrize("changes", [
    {"exp": 1}, {"iat": 1}, {"aud": "wrong"}, {"aud": [MCP["audience"], "wrong"]},
    {"iss": "wrong"}, {"sub": ""}, {"sid": ""}, {"role": "admin"}, {"jti": None},
    {"purpose": "delegated"}, {"scope": None}, {"purpose": "confirmation"},
    {"application": "unknown"}, {"application": "inspector", "role": "customer_read", "attention_id": "ATT-01"},
])
async def test_reject_invalid_jwt(client, services, changes):
    response = await client.post("/tools", json=call(), headers={"authorization": services.bearer(**changes)})
    assert response.status_code == 401
    assert not services.calls


@pytest.mark.parametrize("changes", [
    {"role": "advisor"}, {"attention_id": None}, {"exp": int(time.time()) + 600},
])
async def test_only_short_lived_customer_sessions_can_omit_the_service_credential(client, services, changes):
    claims = {"application": "inspector", "role": "customer_read", "attention_id": "ATT-01"}
    client.headers["authorization"] = services.bearer(**(claims | changes))
    del client.headers["x-service-authorization"]
    response = await client.post("/tools", json=call())
    assert response.status_code == 401
    assert not services.calls


@pytest.mark.parametrize("headers, status", [
    ({"x-service-authorization": "wrong"}, 401), ({"origin": "https://invalid.test"}, 403),
    ({"authorization": "Basic test"}, 401), ({"x-attention-id": "ATT-02"}, 200),
    ({"mcp-session-id": "unbound"}, 200), ({"x-consent-ref": "unrelated"}, 200),
    ([("x-attention-id", "ATT-01"), ("x-attention-id", "ATT-02")], 400),
])
async def test_reject_injected_identity(client, services, headers, status):
    response = await client.post("/tools", json=call(), headers=headers)
    assert response.status_code == status
    if status == 200:
        assert response.json()["error"]["code"] == -32003
    assert not services.calls


@pytest.mark.parametrize("changes", [{"sid": "S2"}, {"sub": "A02"}, {"scope": "tools:list"}])
async def test_reject_other_owner_or_insufficient_permission(client, services, changes):
    response = await client.post("/tools", json=call(), headers={"authorization": services.bearer(**changes)})
    assert response.json()["error"]["code"] == -32003
    assert not services.calls


@pytest.mark.parametrize("body", [
    call("Reverse_Transaction", claim_id="REC-0001"), call("reverse_transaction", claim_id="REC-0001"),
    call("unknown"), rpc("tools/list"),
])
async def test_permissions_are_case_sensitive_and_enforced(client, services, body):
    token = services.bearer(scope="transactions:read transactions:reverse")
    result = await client.post("/tools", json=body, headers={"authorization": token})
    assert result.json()["error"]["code"] == -32003
    assert not services.calls


@pytest.mark.parametrize("body", [
    call(extra=1), call(date_from="2025-02-30"), call(date_to=None),
    call(date_from="2025-04-02", date_to="2025-04-01"),
    call("verify_payment", pair={"original_id": "A", "disputed_id": "A"}),
    call("verify_payment", pair={"original_id": "A", "disputed_id": "B", "extra": 1}),
    call("detect_duplicates", transactions=[{"amount": 1}]),
    call("notify_customer", claim_id="A", recipient="B"),
    rpc("tools/call", name="get_transactions", extra=1), rpc("tools/list", cursor=1),
])
async def test_invalid_inputs_do_not_reach_server(client, services, body):
    result = await client.post("/tools", json=body)
    assert result.json()["error"]["code"] == -32602
    assert not services.calls


@pytest.mark.parametrize("headers", [{}, {"x-consent-ref": "expired"}])
async def test_requires_current_consent(client, services, headers):
    body = call("create_claim", pair={"original_id": "A", "disputed_id": "B"})
    response = await client.post("/tools", json=body, headers=headers)
    assert response.json()["result"]["isError"] is True
    assert not services.calls


async def test_confirmation_is_bound_to_claim(client, services):
    client.headers.pop("mcp-session-id")
    client.headers["authorization"] = services.bearer(**APPROVAL)
    await initialize(client)
    listing = await client.post("/tools", json=rpc("tools/list"))
    assert [t["name"] for t in listing.json()["result"]["tools"]] == ["reverse_transaction"]
    services.calls.clear()
    for body in (call(), call("reverse_transaction", claim_id="REC-0002")):
        assert (await client.post("/tools", json=body)).json()["error"]["code"] == -32003
    assert not services.calls
    valid = call("reverse_transaction", claim_id="REC-0001")
    await client.post("/tools", json=valid)
    assert [data for _, data in services.calls] == [valid]
    assert services.opa[-1][1]["claim_id"] == "REC-0001"


@pytest.mark.parametrize("field", MCP["confirmation"]["signedBinding"])
async def test_confirmation_requires_all_signed_fields(client, services, field):
    token = services.bearer(**{**APPROVAL, field: None})
    body = call("reverse_transaction", claim_id="REC-0001")
    response = await client.post("/tools", json=body, headers={"authorization": token})
    assert response.status_code == 401
    assert not services.calls


@pytest.mark.parametrize("path", ["/cas/introspect", "/opa/decision"])
async def test_outage_blocks_new_request_even_after_discovery(client, services, path):
    await client.post("/tools", json=rpc("tools/list"))
    services.calls.clear()
    services.outage = path
    for body in (call(), rpc("tools/list")):
        assert (await client.post("/tools", json=body)).status_code == 503
    assert not services.calls


async def test_policy_must_explicitly_allow_and_session_must_be_active(client, services):
    services.denied.add("get_transactions")
    result = await client.post("/tools", json=call())
    assert result.json()["error"]["code"] == -32003
    services.decision = {"allow": 1}
    assert (await client.post("/tools", json=call())).status_code == 503
    services.introspection["sid"] = "other"
    assert (await client.post("/tools", json=call())).json()["error"]["code"] == -32003
    services.introspection = {"active": False}
    assert (await client.post("/tools", json=call())).status_code == 401
    assert not services.calls


async def test_invalid_payloads_and_unknown_methods(client, services):
    async def oversized():
        yield b" " * 262144
        yield b"x"

    assert (await client.post("/tools", content=oversized())).status_code == 413
    assert (await client.post("/tools", json=[call()])).status_code == 400
    assert (await client.post("/tools", json=rpc("resources/read"))).json()["error"]["code"] == -32601
    assert not services.calls


async def test_notifications_ping_and_termination(client, services):
    for method, params in (("initialized", {}), ("cancelled", {"requestId": "rpc-7"})):
        body = {"jsonrpc": "2.0", "method": f"notifications/{method}", "params": params}
        assert (await client.post("/tools", json=body)).status_code == 202
        assert services.calls[-1][1] == body
    assert (await client.post("/tools", json=rpc("ping"))).status_code == 200
    assert (await client.delete("/tools")).status_code == 204
    assert (await client.post("/tools", json=call())).json()["error"]["code"] == -32003
    assert len(services.calls) == 4


class Events(httpx.AsyncByteStream):
    def __init__(self):
        self.started = asyncio.Event()
        self.closed = False

    async def __aiter__(self):
        yield b"data: {}\n\n"
        self.started.set()
        await asyncio.Event().wait()

    async def aclose(self):
        self.closed = True


async def test_sse_cancel_releases_connection(client, services):
    services.events = Events()
    stream = asyncio.create_task(client.get("/tools", headers={"last-event-id": "e7"}))
    await asyncio.wait_for(services.events.started.wait(), timeout=2)
    stream.cancel()
    with pytest.raises(asyncio.CancelledError):
        await stream
    assert services.events.closed
    assert services.calls[-1][0]["last-event-id"] == "e7"
