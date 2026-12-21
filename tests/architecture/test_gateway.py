"""Run the local Gateway against the isolated catalog and the simulator's OPA rules."""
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
from checks import assert_public_contract

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mcp-gateway/src"))
sys.path.insert(0, str(ROOT / "mocks"))

import opa
from cas import Token
from cas.models import Assignment, Decision, Failure
from mcp_gateway.main import create_app


class Gateway:
    http: httpx.AsyncClient
    upstream: httpx.AsyncClient

    def __init__(self, server, tmp_path, monkeypatch):
        self.server = server
        self.forwarded = []
        self.publication = tmp_path / "publication.yaml"
        self.policies = tmp_path / "access.yaml"
        self.publication.write_text(
            "tools:\n  add: {published: true}\n  multiply: {published: true}\n", encoding="utf-8"
        )
        self.policies.write_text(
            "tools:\n"
            "  add: {scope: 'math:add', roles: [advisor], applications: [host], environments: [test]}\n"
            "  multiply: {scope: 'math:multiply', roles: [advisor], applications: [host], environments: [test]}\n",
            encoding="utf-8",
        )
        self.host = token_urlsafe()
        self.mocks = token_urlsafe()
        for name in list(os.environ):
            if name.startswith("GATEWAY_"):
                monkeypatch.delenv(name)
        monkeypatch.setenv("APP_PROFILE", "test")
        monkeypatch.setenv("FRAUD_PUBLIC_KEY_FILE", str(server.events.parent / "public.pem"))
        monkeypatch.setenv("FRAUD_HOST_GATEWAY_TOKEN", self.host)
        monkeypatch.setenv("FRAUD_GATEWAY_SERVER_TOKEN", server.gateway)
        monkeypatch.setenv("FRAUD_GATEWAY_MOCKS_TOKEN", self.mocks)
        monkeypatch.delenv("FRAUD_MCP_AUDIENCE", raising=False)
        monkeypatch.setenv("GATEWAY_PROXY__SERVER_URL", server.url + "/mcp")
        monkeypatch.setenv("GATEWAY_SECURITY__PUBLICATION_FILE", str(self.publication))
        monkeypatch.setenv("OPA_POLICY_FILE", str(self.policies))

    async def handle(self, request):
        if request.url.path == "/mcp":
            assert str(request.url) == self.server.url + "/mcp"
            self.forwarded.append(json.loads(request.content or "{}"))
            return await self.upstream.send(request)
        assert request.headers["x-service-authorization"] == self.mocks
        payload = jwt.decode(
            request.headers["authorization"].removeprefix("Bearer "), self.server.key.public_key(),
            algorithms=["RS256"], audience="http://127.0.0.1:8100/tools", issuer="http://127.0.0.1:8300/cas",
        )
        token = Token.model_validate(payload)
        if request.url.path == "/cas/introspect":
            return httpx.Response(200, json={
                "active": True, "sub": token.sub, "sid": token.sid, "attention_id": token.attention_id,
            })
        assert request.url.path == "/opa/decision"
        decision = Decision.model_validate_json(request.content)
        try:
            opa.authorize(decision, token, Assignment("user", "context", "", ""), None, None)
        except Failure:
            return httpx.Response(200, json={"allow": False})
        return httpx.Response(200, json={"allow": True})

    async def connect(self, permissions):
        now = int(time.time())
        token = jwt.encode({
            "iat": now, "exp": now + 300, "iss": "http://127.0.0.1:8300/cas",
            "aud": "http://127.0.0.1:8100/tools", "sid": "session", "sub": "user", "role": "advisor",
            "jti": token_urlsafe(), "purpose": "session", "scope": permissions, "attention_id": "context",
        }, self.server.key, algorithm="RS256")
        headers = {
            "Authorization": "Bearer " + token, "X-Service-Authorization": self.host,
            "X-Attention-Id": "context", "Accept": "application/json, text/event-stream",
        }
        session = Session(self.http, headers)
        result = await session.rpc("initialize", protocolVersion="2025-11-25", capabilities={},
                                   clientInfo={"name": "test", "version": "1"})
        headers["MCP-Session-Id"] = result.headers["MCP-Session-Id"]
        assert (await session.rpc("notifications/initialized")).status_code == 202
        return session


class Session:
    def __init__(self, http, headers):
        self.http = http
        self.headers = headers

    async def rpc(self, method, **params):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if not method.startswith("notifications/"):
            body["id"] = 1
        return await self.http.post("/tools", headers=self.headers, json=body)

    async def tools(self):
        return (await self.rpc("tools/list")).json()["result"]["tools"]

    async def call(self, name, arguments):
        return (await self.rpc("tools/call", name=name, arguments=arguments)).json()


@pytest_asyncio.fixture
async def gateway(server, tmp_path, monkeypatch):
    gateway = Gateway(server, tmp_path, monkeypatch)
    app = create_app(transport=httpx.MockTransport(gateway.handle))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(trust_env=False) as gateway.upstream,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8100", trust_env=False
        ) as gateway.http,
    ):
        yield gateway


@pytest.mark.asyncio
async def test_published_calculation_requires_permission(gateway, case):
    authorized = await gateway.connect(case.permissions["authorized"])
    denied = await gateway.connect(case.permissions["denied"])
    operation, = await authorized.tools()
    assert_public_contract(operation, case)
    answer = await authorized.call(case.name, case.arguments)
    assert not answer["result"]["isError"]
    assert answer["result"]["structuredContent"] == case.expected
    await assert_inaccessible(gateway, denied, case)


@pytest.mark.asyncio
async def test_gateway_exposes_only_the_registered_contract(gateway, case):
    client = await gateway.connect(case.permissions["both"])
    operation, = await client.tools()
    assert_public_contract(operation, case)
    unknown = await client.call(*case.unregistered)
    assert unknown["error"]["code"] == -32003


@pytest.mark.asyncio
async def test_gateway_rejects_missing_credentials_before_forwarding(gateway, case):
    client = await gateway.connect(case.permissions["authorized"])
    del client.headers["Authorization"]
    before = list(gateway.forwarded)
    discovery = await client.rpc("tools/list")
    call = await client.rpc("tools/call", name=case.name, arguments=case.arguments)
    for response in (discovery, call):
        assert response.status_code == 401
        assert response.json() == {"code": "invalid_credentials"}
    assert gateway.forwarded == before


async def assert_inaccessible(gateway, client, case):
    assert await client.tools() == []
    before = list(gateway.forwarded)
    result = await client.call(case.name, case.arguments)
    assert result["error"]["code"] == -32003
    assert gateway.forwarded == before


@pytest.mark.asyncio
@pytest.mark.parametrize("publication", [
    None, "{}", "tools: {}", "tools: {add: {}, multiply: {}}",
    "tools: {add: {published: false}, multiply: {published: false}}",
    "tools: {add: {published: 1}, multiply: {published: 'true'}}",
    "tools: {add: {published: yes}, multiply: {published: on}}",
])
async def test_only_explicit_publication_enables_discovery_and_direct_calls(gateway, case, publication):
    authorized = await gateway.connect(case.permissions["authorized"])
    denied = await gateway.connect(case.permissions["denied"])
    assert [tool["name"] for tool in await authorized.tools()] == [case.name]
    if publication is None:
        gateway.publication.unlink()
    else:
        gateway.publication.write_text(publication, encoding="utf-8")
    for client in (authorized, denied):
        await assert_inaccessible(gateway, client, case)


@pytest.mark.asyncio
@pytest.mark.parametrize("policy", [None, "{}", "tools: {}", "tools: {add: {}, multiply: {}}"])
async def test_opa_revocation_after_discovery_stops_calls_until_restored(gateway, case, policy):
    client = await gateway.connect(case.permissions["authorized"])
    assert [tool["name"] for tool in await client.tools()] == [case.name]
    original = gateway.policies.read_text(encoding="utf-8")
    if policy is None:
        gateway.policies.unlink()
    else:
        gateway.policies.write_text(policy, encoding="utf-8")
    before = list(gateway.forwarded)
    answer = await client.call(case.name, case.arguments)
    assert answer["error"]["code"] == -32003
    assert gateway.forwarded == before
    assert await client.tools() == []
    gateway.policies.write_text(original, encoding="utf-8")
    assert [tool["name"] for tool in await client.tools()] == [case.name]
    answer = await client.call(case.name, case.arguments)
    assert answer["result"]["structuredContent"] == case.expected


@pytest.mark.asyncio
@pytest.mark.parametrize("dimension,allowed,denied", [
    ("roles", "advisor", "other"), ("applications", "host", "inspector"), ("environments", "test", "local"),
])
async def test_opa_requires_explicit_role_application_and_environment(gateway, case, dimension, allowed, denied):
    client = await gateway.connect(case.permissions["authorized"])
    original = gateway.policies.read_text(encoding="utf-8")
    for replacement in (f"{dimension}: [{denied}]", f"{dimension}: []"):
        gateway.policies.write_text(original.replace(f"{dimension}: [{allowed}]", replacement), encoding="utf-8")
        await assert_inaccessible(gateway, client, case)
