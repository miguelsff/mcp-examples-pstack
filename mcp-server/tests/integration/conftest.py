import json
import os
import sys
import time
from pathlib import Path
from secrets import token_urlsafe

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from mcp_server.server import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts/fraud"
sys.path.insert(0, str(CONTRACT.parents[1] / "tests"))

from advisor import contracts
from advisor.server import advisor_registry

CALLS = json.loads((CONTRACT / "examples.v1.json").read_text(encoding="utf-8"))["calls"]
TOOLS = json.loads((CONTRACT / "tools.v1.json").read_text(encoding="utf-8"))["tools"]
PERMISSIONS = json.loads((CONTRACT / "http.v1.json").read_text(encoding="utf-8"))["mcp"]["permissions"]
ORIGIN = "http://127.0.0.1:8300"


@pytest.fixture(scope="session")
def keys():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Demo:
    client: httpx.AsyncClient

    def __init__(self, keys, advisor):
        self.advisor = advisor
        self.permissions = contracts.http()["mcp"]["permissions"] if advisor else PERMISSIONS
        calls = contracts.calls() if advisor else CALLS
        tools = contracts.catalog() if advisor else TOOLS
        self.keys = keys
        self.gateway = token_urlsafe()
        self.service = token_urlsafe()
        self.requests = []
        self.overrides = {}
        self.inputs = {name: samples[0]["input"] for name, samples in calls.items()}
        self.outputs = {name: samples[0]["output"] for name, samples in calls.items()}
        self.tools = {tool["name"]: tool for tool in tools}

    def headers(self, confirmation=False, **claims):
        now = int(time.time())
        session = {
            "iat": now, "exp": now + 900, "iss": ORIGIN + "/cas",
            "aud": "http://127.0.0.1:8100/tools", "sid": "S1", "sub": "A01",
            "role": "advisor" if self.advisor else "customer_claims", "jti": token_urlsafe(), "purpose": "session",
            "scope": "tools:list " + " ".join(
                spec["scope"] for spec in self.permissions.values() if spec["purpose"] == "session"
            ),
        }
        if confirmation:
            session.update(
                exp=now + 60, purpose="confirmation", scope="transactions:reverse",
                attention_id="ATT-01", approval_ref=token_urlsafe(), claim_id="REC-0001",
                transaction_id="MOV-1007", amount="899.00", currency="PEN",
            )
        token = jwt.encode(session | claims, self.keys, algorithm="RS256")
        return {
            "Authorization": "Bearer " + token, "X-Service-Authorization": self.gateway,
            "X-Attention-Id": "ATT-01", "Accept": "application/json, text/event-stream",
        }

    async def rpc(self, method, headers, params=None):
        body = {"method": method, "jsonrpc": "2.0", "params": params or {}}
        if not method.startswith("notifications/"):
            body["id"] = 13
        return await self.client.post("/mcp", json=body, headers=headers)

    async def connect(self, **claims):
        headers = self.headers(**claims)
        response = await self.rpc("initialize", headers, {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "gateway", "version": "1.0"},
        })
        assert response.status_code == 200, response.text
        headers["MCP-Session-Id"] = response.headers["mcp-session-id"]
        ready = await self.rpc("notifications/initialized", headers)
        assert ready.status_code == 202
        return headers

    async def call(self, headers, name, args=None):
        response = await self.rpc("tools/call", headers, {
            "name": name, "arguments": self.inputs[name] if args is None else args,
        })
        assert response.json()["id"] == 13, response.text
        return response.json()

    def upstream(self, request):
        path = request.url.path
        body = json.loads(request.content) if request.content else {}
        self.requests.append((request.method, path, body, dict(request.url.params)))
        if path in ("/api/chat", "/foundry/summary"):
            assert "authorization" not in request.headers
            assert "x-service-authorization" not in request.headers
        else:
            assert request.headers["x-service-authorization"] == self.service
            if not path.startswith("/cas/"):
                assert request.headers["authorization"] == "Bearer delegated"
                assert "x-consent-ref" not in request.headers
        if custom := self.overrides.get((request.method, path)):
            if isinstance(custom, Exception):
                raise custom
            return custom
        if path == "/foundry/summary":
            data = {"summary": body["choices"][0]}
        elif path == "/cas/introspect":
            assert ("pair" in body) == ("x-consent-ref" in request.headers)
            data = {"active": True, "sub": "A01", "sid": "S1", "attention_id": "ATT-01"}
        elif path == "/cas/context":
            data = {"sub": "A01", "sid": "S1", "attention_id": "ATT-01", "products": ["CARD-0001"]}
        elif path == "/cas/exchange":
            spec = self.permissions[body["tool"]]
            assert body["scope"] in spec["delegatedScopes"]
            assert body["audience"] == ORIGIN + "/" + body["scope"].split(":")[0]
            assert set(body) == {"tool", "scope", "audience", "attention_id",
                                 *spec.get("exchangeRequired", [])}
            if body["tool"] == "create_claim":
                assert request.headers["x-consent-ref"] == "consent"
            data = {"access_token": "delegated", "token_type": "Bearer", "expires_in": 30}
        elif path.endswith("/notification-context"):
            data = {"template": "reversed", "template_data": self.outputs["reverse_transaction"],
                    "recipient_ref": "private"}
        else:
            name = {
                "/bank/claims": "create_claim", "/bank/transactions": "get_transactions",
                "/bank/claims/REC-0001/reversal": "reverse_transaction",
                "/payments/verify": "verify_payment", "/messages/notifications": "notify_customer",
            }[path]
            data = self.outputs[name]
        return httpx.Response(200, json=data)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def demo(monkeypatch, tmp_path, keys, request):
    demo = Demo(keys, getattr(request, "param", None) == "advisor")
    key_path = tmp_path / "public.pem"
    key_path.write_bytes(keys.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    ollama = getattr(request, "param", None) == "ollama"
    monkeypatch.setenv("APP_PROFILE", "local" if ollama else "test")
    for key in tuple(os.environ):
        if key.startswith("SERVER_"):
            monkeypatch.delenv(key)
    if ollama:
        monkeypatch.setenv("SERVER_LLM__PROVIDER", "ollama")
    monkeypatch.delenv("FRAUD_MCP_AUDIENCE", raising=False)
    monkeypatch.setenv("FRAUD_PUBLIC_KEY_FILE", str(key_path))
    monkeypatch.setenv("FRAUD_GATEWAY_SERVER_TOKEN", demo.gateway)
    monkeypatch.setenv("FRAUD_SERVER_MOCKS_TOKEN", demo.service)
    transport = httpx.MockTransport(demo.upstream)
    if demo.advisor:
        with advisor_registry():
            app = create_app(transport=transport)
    else:
        app = create_app(transport=transport)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8200",
        ) as demo.client:
            yield demo
