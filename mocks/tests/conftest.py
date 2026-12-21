import asyncio
import json
import os
import sys
from pathlib import Path
from secrets import token_urlsafe

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mocks"))
from main import create_app


@pytest.fixture(scope="session")
def key():
    return generate_private_key(65537, 2048)


@pytest.fixture
def configured(monkeypatch, tmp_path, key):
    pem = tmp_path / "cas.pem"
    pem.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ))
    monkeypatch.setenv("APP_PROFILE", "test")
    monkeypatch.setenv("FRAUD_PRIVATE_KEY_FILE", str(pem))
    monkeypatch.delenv("OPA_POLICY_FILE", raising=False)
    for customer in ("A", "B"):
        monkeypatch.setenv(f"FRAUD_CUSTOMER_{customer}_PASSWORD", token_urlsafe())
    monkeypatch.delenv("FRAUD_MCP_AUDIENCE", raising=False)
    monkeypatch.delenv("FRAUD_MOCKS_PORT", raising=False)
    for service in ("HOST", "GATEWAY", "SERVER"):
        monkeypatch.setenv(f"FRAUD_{service}_MOCKS_TOKEN", token_urlsafe())


class Client:
    def __init__(self, app, customer):
        self.app = app
        self.customer = customer
        session = self.login()
        self.attention = session["attention_id"]
        self.session = session["access_token"]

    def request(self, method, path, **kwargs):
        async def send():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app),
                base_url="http://127.0.0.1:8300", trust_env=False,
            ) as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(send())

    def call(self, path, body=None, *, service="server", token=None, ref=None, status=200, get=False):
        headers = {"X-Service-Authorization": os.environ[f"FRAUD_{service.upper()}_MOCKS_TOKEN"]}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        if ref is not None:
            headers["X-Consent-Ref"] = ref
        if get:
            result = self.request("GET", path, params=body, headers=headers)
        else:
            result = self.request("POST", path, json=body, headers=headers)
        assert result.status_code == status
        assert result.headers["Cache-Control"] == "no-store"
        return result.json()

    def login(self):
        channel = self.call("/cas/login", {
            "username": f"cliente-{self.customer.lower()}",
            "password": os.environ[f"FRAUD_CUSTOMER_{self.customer}_PASSWORD"],
        }, service="host")
        return self.call("/cas/exchange/mcp", service="host", token=channel["access_token"])

    def consent(self, pair):
        return self.call("/cas/consents", {"attention_id": self.attention, "pair": pair},
                         token=self.session, service="host")["consent_ref"]

    def exchange(self, tool, scope, *, token=None, ref=None, status=200, **resource):
        result = self.call("/cas/exchange", {
            "attention_id": self.attention, "scope": scope, "tool": tool,
            "audience": "http://127.0.0.1:8300/" + scope.split(":")[0], **resource,
        }, token=token or self.session, ref=ref, status=status)
        if status == 200:
            assert 0 < result["expires_in"] <= 30
            return result["access_token"]
        return result

    def register(self, pair, **fields):
        grant = self.exchange("create_claim", "bank:claims:create", ref=self.consent(pair), pair=pair)
        return self.call("/bank/claims", {"pair": pair, **fields}, token=grant)


@pytest.fixture
def client(configured, request):
    return Client(create_app(), getattr(request, "param", "A"))


@pytest.fixture(scope="session")
def calls():
    path = ROOT / "contracts/fraud/examples.v1.json"
    return json.loads(path.read_text(encoding="utf-8"))["calls"]


@pytest.fixture
def pair(calls):
    return calls["verify_payment"][0]["input"]["pair"]
