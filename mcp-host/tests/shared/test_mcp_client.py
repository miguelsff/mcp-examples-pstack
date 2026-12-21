import json
from functools import partial
from types import SimpleNamespace

import httpx
import pytest

from mcp_host.settings import McpSettings
from mcp_host.shared.errors import Failure, LostConfirmationReply
from mcp_host.shared.identity import Identity
from mcp_host.shared.mcp_client import client


pytestmark = pytest.mark.asyncio

IDENTITY = Identity("A01", "ATT-01", "ordinary", float("inf"))
CLAIM = {"claim_id": "REC-0001"}
ORDINARY = [
    "get_transactions", "detect_duplicates", "verify_payment", "summarize_case",
    "create_claim", "notify_customer",
]


@pytest.fixture
def gateway(monkeypatch):
    requests = []
    stub = SimpleNamespace(requests=requests, fault=None, catalog=None)

    def handle(request):
        rpc = json.loads(request.content) if request.method == "POST" else {}
        requests.append((request.headers, rpc))
        method = rpc.get("method")
        if method == "initialize":
            result = {
                "protocolVersion": rpc["params"]["protocolVersion"], "capabilities": {"tools": {}},
                "serverInfo": {"name": "gateway", "version": "1"},
            }
        elif method == "tools/list":
            private = request.headers["authorization"] == "Bearer approval"
            names = stub.catalog or (["reverse_transaction"] if private else ORDINARY)
            result = {"tools": [{"name": n, "inputSchema": {"type": "object"}} for n in names]}
        elif method == "tools/call":
            if stub.fault:
                return stub.fault(rpc)
            result = {"content": [], "structuredContent": {"status": "ok"}}
        else:
            return httpx.Response(202)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": rpc["id"], "result": result})

    http_client = partial(httpx.AsyncClient, transport=httpx.MockTransport(handle))
    monkeypatch.setattr(client, "httpx", SimpleNamespace(AsyncClient=http_client, TransportError=httpx.TransportError))
    settings = McpSettings(gateway_url="http://127.0.0.1:8100/tools", timeout_seconds=2)
    stub.connect = client.Gateway(settings, "gateway-key").connect
    return stub


async def test_private_headers_and_separate_sessions(gateway, caplog):
    async with gateway.connect(IDENTITY, consent="consent-ref") as tools:
        assert await tools.call("get_transactions", {}) == {"status": "ok"}
        await tools.call("create_claim", {"pair": {"original_id": "A", "disputed_id": "B"}})
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("reverse_transaction", CLAIM)
    async with gateway.connect(IDENTITY, confirmation="approval") as tools:
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("get_transactions", {})
        with pytest.raises(Failure, match="invalid_input"):
            await tools.call("reverse_transaction", CLAIM | {"amount": "899.00"})
        await tools.call("reverse_transaction", CLAIM)
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("reverse_transaction", CLAIM)
    async with gateway.connect(IDENTITY) as tools:
        with pytest.raises(Failure, match="consent_required"):
            await tools.call("create_claim", {})
        await tools.call("notify_customer", CLAIM)

    sessions = iter(["ordinary", "approval", "ordinary"])
    seen = []
    for headers, rpc in gateway.requests:
        method = rpc.get("method")
        name = rpc.get("params", {}).get("name")
        if method == "initialize":
            bearer = next(sessions)
        if method in ("initialize", "tools/list", "tools/call"):
            seen.append(name or method)
        assert headers["x-service-authorization"] == "gateway-key"
        assert headers["x-attention-id"] == IDENTITY.attention_id
        assert headers["authorization"] == f"Bearer {bearer}"
        assert headers.get("x-consent-ref") == ("consent-ref" if name == "create_claim" else None)
        if name == "reverse_transaction":
            assert rpc["params"]["arguments"] == CLAIM
        for secret in ("gateway-key", "approval", "ordinary", "consent-ref"):
            assert secret not in str(rpc) + caplog.text
    assert seen == [
        "initialize", "tools/list", "get_transactions", "create_claim",
        "initialize", "tools/list", "reverse_transaction",
        "initialize", "tools/list", "notify_customer",
    ]


async def test_mixed_credentials_and_unexpected_catalog_are_denied(gateway):
    with pytest.raises(Failure, match="forbidden"):
        async with gateway.connect(IDENTITY, consent="consent-ref", confirmation="approval"):
            pytest.fail("mixed credentials accepted")
    assert not gateway.requests
    gateway.catalog = ORDINARY + ["reverse_transaction"]
    with pytest.raises(Failure, match="forbidden"):
        async with gateway.connect(IDENTITY):
            pytest.fail("unexpected catalog accepted")


@pytest.mark.parametrize(("error", "code"), [
    ({"error": {"code": -32003, "message": "sensitive"}}, "forbidden"),
    ({"error": {"code": -32602, "message": "sensitive"}}, "invalid_input"),
    ({"result": {"isError": True, "content": [{"type": "text", "text": "claim_not_reversible"}]}},
     "claim_not_reversible"),
    ({"result": {"isError": True, "content": [{"type": "text", "text": "sensitive"}]}},
     "outcome_unknown"),
    ({"result": {"content": []}}, "outcome_unknown"),
])
async def test_only_known_errors_reach_the_caller(gateway, error, code):
    gateway.fault = lambda rpc: httpx.Response(200, json={"jsonrpc": "2.0", "id": rpc["id"], **error})
    with pytest.raises(Failure, match=f"^{code}$"):
        async with gateway.connect(IDENTITY, confirmation="approval") as tools:
            await tools.call("reverse_transaction", CLAIM)


@pytest.mark.parametrize(("fault", "code"), [
    ("dependency_unavailable", "dependency_unavailable"),
    ("upstream_unavailable", "outcome_unknown"),
    ("timeout", "outcome_unknown"),
])
async def test_transport_never_retries_write_on_its_own(gateway, fault, code):
    def fail(rpc):
        if fault == "timeout":
            raise httpx.ReadTimeout("no response")
        return httpx.Response(503, json={"code": fault})

    gateway.fault = fail
    with pytest.raises(Failure, match=f"^{code}$") as caught:
        async with gateway.connect(IDENTITY, confirmation="approval") as tools:
            await tools.call("reverse_transaction", CLAIM)
    if fault == "timeout":
        assert isinstance(caught.value, LostConfirmationReply)
    assert sum(rpc.get("method") == "tools/call" for _, rpc in gateway.requests) == 1
