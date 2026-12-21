import time

import httpx
import pytest

from mcp_server.shared.security import transport

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("changes", [
    {"iss": "http://other"}, {"aud": "http://other"}, {"role": "other"},
    {"sid": ""}, {"jti": ""}, {"sub": ""}, {"purpose": "delegated"},
    {"exp": 1}, {"iat": int(time.time()) + 500},
    {"confirmation": True, "exp": int(time.time()) + 120},
    {"confirmation": True, "approval_ref": ""}, {"confirmation": True, "amount": "-899.00"},
])
async def test_reject_invalid_claims_before_cas(demo, changes):
    response = await demo.rpc("initialize", demo.headers(**changes))
    assert response.status_code == 401
    assert not demo.requests


async def test_require_gateway_and_valid_signature(demo, caplog):
    headers = demo.headers()
    token = headers.pop("X-Service-Authorization")
    assert (await demo.rpc("initialize", headers)).status_code == 401
    headers["X-Service-Authorization"] = token
    bearer, signature = headers["Authorization"].rsplit(".", 1)
    headers["Authorization"] = bearer + "." + ("a" if signature[0] != "a" else "b") + signature[1:]
    response = await demo.rpc("initialize", headers)
    assert response.status_code == 401
    assert not demo.requests
    for secret in (token, headers["Authorization"], demo.service):
        assert secret not in response.text + caplog.text


async def test_binding_delete_and_expiration(demo, monkeypatch):
    original = await demo.connect()
    for headers in (demo.headers(sid="other"), demo.headers(sub="other"), {"X-Attention-Id": "ATT-02"}):
        assert (await demo.rpc("tools/list", original | headers)).json()["error"]["code"] == -32003
    assert (await demo.client.delete("/mcp", headers=original)).is_success
    assert (await demo.rpc("tools/list", original)).json()["error"]["code"] == -32003
    expired = await demo.connect(exp=int(time.time()) + 30)
    with monkeypatch.context() as patch:
        patch.setattr(transport, "time", lambda: time.time() + 31)
        await demo.connect()
    assert (await demo.rpc("tools/list", expired)).json()["error"]["code"] == -32003


async def test_each_request_uses_its_own_access(demo):
    headers = await demo.connect()
    reduced = headers | demo.headers(scope="tools:list transactions:read")
    tools = (await demo.rpc("tools/list", reduced)).json()["result"]["tools"]
    assert {t["name"] for t in tools} == {"get_transactions", "detect_duplicates"}
    assert (await demo.call(reduced, "verify_payment"))["error"]["code"] == -32003
    assert (await demo.call(headers, "verify_payment"))["result"]["structuredContent"]["verdict"] == "confirmed"
    assert (await demo.rpc("tools/list", headers | demo.headers(scope="transactions:read"))).json()[
        "error"
    ]["code"] == -32003


@pytest.mark.parametrize("response,status", [
    (httpx.Response(200, json={"active": False}), 401),
    (httpx.Response(503), 503),
    (httpx.ConnectError("offline"), 503),
])
async def test_deny_revocation_or_unavailable_cas(demo, response, status):
    headers = await demo.connect()
    demo.overrides["POST", "/cas/introspect"] = response
    assert (await demo.rpc("tools/list", headers)).status_code == status
    assert (await demo.rpc("tools/call", headers, {"name": "get_transactions"})).status_code == status
    assert not any(path == "/cas/exchange" for _, path, *_ in demo.requests)


async def test_invalid_consent_is_not_delegated(demo):
    headers = await demo.connect() | {"X-Consent-Ref": "expired"}
    demo.overrides["POST", "/cas/introspect"] = httpx.Response(403, json={"code": "consent_required"})
    result = (await demo.call(headers, "create_claim"))["result"]
    assert result["isError"] and result["content"][0]["text"] == "consent_required"
    assert (await demo.call(headers, "get_transactions"))["error"]["code"] == -32003
    assert not any(path == "/cas/exchange" for _, path, *_ in demo.requests)


async def test_cas_exchange_failure_and_private_details(demo, caplog):
    headers = await demo.connect()
    demo.overrides["POST", "/cas/exchange"] = httpx.Response(
        503, json={"message": "sensitive-detail"},
    )
    response = await demo.rpc("tools/call", headers, {"name": "get_transactions"})
    assert response.status_code == 503
    assert "sensitive-detail" not in response.text + caplog.text
    assert not any(path == "/bank/transactions" for _, path, *_ in demo.requests)
