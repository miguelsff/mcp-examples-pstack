import json
from time import monotonic

import httpx
import pytest

from mcp_host.shared.errors import Failure
from mcp_host.shared.identity import Identity
from mcp_host.shared.security.cas import CAS


pytestmark = pytest.mark.asyncio

URL = "http://127.0.0.1:8300/cas"
IDENTITY = Identity("CUS-0001", "ATT-01", "ordinary", float("inf"), "session")
TOKEN = {"token_type": "Bearer", "expires_in": 900, "access_token": "ordinary"}
ACTIVE = {"active": True, "attention_id": "ATT-01", "sub": "CUS-0001", "sid": "session"}


async def test_private_calls_and_credentials(caplog):
    received = []
    pair = {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}

    session = TOKEN | {"customer_id": "CUS-0001", "attention_id": "ATT-01", "sid": "session"}

    def handle(request):
        received.append((request.url.path, request.headers, json.loads(request.content)))
        result = {
            "/cas/login": session | {"access_token": "channel-token"},
            "/cas/exchange/mcp": session,
            "/cas/introspect": ACTIVE,
            "/cas/consents": {"consent_ref": "consent-ref"},
            "/cas/logout": {"active": False},
        }[request.url.path]
        return httpx.Response(200, json=result, headers={"set-cookie": "bad=cookie"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        cas = CAS(http, URL, "service-key")
        start = monotonic()
        identity = await cas.login("cliente-a", "customer-password")
        assert start + 900 <= identity.expires_at <= monotonic() + 900
        await cas.check(identity)
        assert await cas.consent(identity, pair) == "consent-ref"
        await cas.logout(identity)

    assert [body for _, _, body in received] == [
        {"username": "cliente-a", "password": "customer-password"},
        {},
        {"attention_id": "ATT-01"},
        {"attention_id": "ATT-01", "pair": pair},
        {},
    ]
    for path, headers, _ in received:
        assert headers["x-service-authorization"] == "service-key"
        assert "cookie" not in headers
        assert headers.get("authorization") == {
            "/cas/login": None, "/cas/exchange/mcp": "Bearer channel-token",
        }.get(path, "Bearer ordinary")
    for secret in ("ordinary", "channel-token", "service-key", "customer-password", "consent-ref"):
        assert secret not in caplog.text + repr(identity) + repr(cas)


@pytest.mark.parametrize(("payload", "code"), [
    ({"active": False}, "invalid_credentials"),
    (ACTIVE | {"sid": "other"}, "forbidden"),
    (ACTIVE | {"sub": "CUS-0002"}, "forbidden"),
    (ACTIVE | {"attention_id": "ATT-02"}, "forbidden"),
    (ACTIVE | {"active": 1}, "dependency_unavailable"),
    ({"active": True}, "dependency_unavailable"),
])
async def test_session_requires_active_assignment(payload, code):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(Failure, match=code):
            await CAS(http, URL, "key").check(IDENTITY)


async def test_local_expiration_and_unreachable_authority():
    def unavailable(request):
        raise httpx.ReadTimeout("sensitive")

    async with httpx.AsyncClient(transport=httpx.MockTransport(unavailable)) as http:
        cas = CAS(http, URL, "key")
        with pytest.raises(Failure, match="invalid_credentials"):
            await cas.check(Identity("CUS-0001", "ATT-01", "expired", 0, "session"))
        with pytest.raises(Failure, match="dependency_unavailable"):
            await cas.check(IDENTITY)


@pytest.mark.parametrize(("status", "payload", "code"), [
    (401, {"code": "invalid_credentials"}, "invalid_credentials"),
    (503, {"code": "sensitive"}, "dependency_unavailable"),
    (200, TOKEN, "dependency_unavailable"),
    (200, TOKEN | {"expires_in": True}, "dependency_unavailable"),
    (200, TOKEN | {"expires_in": 60, "access_token": "bad\nheader"}, "dependency_unavailable"),
])
async def test_login_rejects_invalid_response(status, payload, code):
    transport = httpx.MockTransport(lambda request: httpx.Response(status, json=payload))
    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(Failure, match=code):
            await CAS(http, URL, "key").login("cliente-a", "secret")
