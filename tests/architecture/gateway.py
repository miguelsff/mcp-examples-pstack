"""Run the local Gateway against the isolated catalog and the simulator's OPA rules."""
import json
import os
import sys
import time
from pathlib import Path
from secrets import token_urlsafe
from shutil import copyfile

import httpx
import jwt
import pytest_asyncio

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
        here = Path(__file__).parent
        self.publication = copyfile(here / "publication.yaml", tmp_path / "publication.yaml")
        self.policies = copyfile(here / "access.yaml", tmp_path / "access.yaml")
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
            opa.authorize(decision, token, Assignment("context", "user", ""), None, None)
        except Failure:
            return httpx.Response(200, json={"allow": False})
        return httpx.Response(200, json={"allow": True})

    async def connect(self, permissions, *, role="customer_claims"):
        now = int(time.time())
        token = jwt.encode({
            "iat": now, "exp": now + 300, "iss": "http://127.0.0.1:8300/cas",
            "aud": "http://127.0.0.1:8100/tools", "sid": "session", "sub": "user", "role": role,
            "jti": token_urlsafe(), "purpose": "session", "scope": permissions, "attention_id": "context",
        }, self.server.key, algorithm="RS256")
        return await self.connect_as(token, "context")

    async def connect_as(self, token, attention, *, direct=False):
        headers = {
            "Authorization": "Bearer " + token,
            "X-Service-Authorization": self.server.gateway if direct else self.host,
            "X-Attention-Id": attention, "Accept": "application/json, text/event-stream",
        }
        session = (
            Session(self.upstream, headers, self.server.url + "/mcp")
            if direct else Session(self.http, headers, "/tools")
        )
        await session.initialize()
        return session


class Session:
    def __init__(self, http, headers, path):
        self.path = path
        self.http = http
        self.headers = headers

    async def initialize(self):
        result = await self.rpc("initialize", protocolVersion="2025-11-25", capabilities={},
                                clientInfo={"name": "test", "version": "1"})
        assert result.status_code == 200, result.text
        self.headers["MCP-Session-Id"] = result.headers["MCP-Session-Id"]
        assert (await self.rpc("notifications/initialized")).status_code == 202

    async def rpc(self, method, **params):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if not method.startswith("notifications/"):
            body["id"] = 1
        return await self.http.post(self.path, headers=self.headers, json=body)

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
