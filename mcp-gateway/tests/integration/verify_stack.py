import argparse
import asyncio
import json
import sys
from time import perf_counter

import httpx
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from jsonschema import Draft202012Validator
from mcp.shared.exceptions import McpError

from isolated_stack import ROOT, isolated_stack


sys.path.insert(0, str(ROOT / "tests"))
from advisor import contracts

TOOLS = {t["name"]: t for t in contracts.catalog()}
ATTENTION = "ATT-01"
ORDINARY = set(TOOLS) - {"reverse_transaction"}


def service_headers(secret, token=None):
    headers = {"X-Service-Authorization": secret}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def client(url, service, token, *, consent=None):
    headers = service_headers(service, token) | {"X-Attention-Id": ATTENTION}

    async def add_consent(request):
        if request.method == "POST" and consent:
            rpc = json.loads(await request.aread())
            if rpc.get("method") == "tools/call" and rpc["params"]["name"] == "create_claim":
                request.headers["X-Consent-Ref"] = consent

    def factory(**kwargs):
        kwargs["follow_redirects"] = False
        return httpx.AsyncClient(**kwargs, trust_env=False, event_hooks={"request": [add_consent]})

    transport = StreamableHttpTransport(url=url, headers=headers, httpx_client_factory=factory)
    return Client(transport, timeout=12, init_timeout=10)


async def catalog(peer, expected):
    tools = await peer.list_tools()
    assert {tool.name for tool in tools} == expected and len(tools) == len(expected)
    for tool in tools:
        spec = TOOLS[tool.name]
        assert tool.annotations.model_dump(exclude_none=True) == spec["annotations"], tool.name
        for schema in ("inputSchema", "outputSchema"):
            assert getattr(tool, schema) == spec[schema], (tool.name, schema)
    return [tool.model_dump(exclude_none=True) for tool in tools]


async def call(peer, tool, arguments):
    result = await peer.call_tool(tool, arguments)
    assert not result.is_error and result.structured_content is not None, tool
    data = result.structured_content
    Draft202012Validator(TOOLS[tool]["outputSchema"]).validate(data)
    return data


async def expect_denied(peer, tool, arguments, code):
    try:
        result = await peer.call_tool(tool, arguments, raise_on_error=False)
    except McpError as exc:
        assert exc.error.code == code, exc.error.code
    else:
        assert result.is_error and result.content[0].text == code, tool


async def login(api, host_key, password):
    headers = service_headers(host_key)
    denied = await api.post(
        "/cas/login", headers=headers, json={"username": "asesor", "password": "wrong"}
    )
    assert denied.status_code == 401 and "access_token" not in denied.json()
    accepted = await api.post(
        "/cas/login", headers=headers, json={"username": "asesor", "password": password}
    )
    identity = accepted.raise_for_status().json()
    assert identity["attention_id"] == ATTENTION and identity["advisor_id"] == "A01"
    return identity["access_token"]


async def ledger_headers(api, service_key, token):
    result = await api.post(
        "/cas/exchange",
        headers=service_headers(service_key, token),
        json={"attention_id": ATTENTION, "audience": str(api.base_url.join("/bank")),
              "scope": "bank:read", "tool": "get_transactions"},
    )
    return service_headers(service_key, result.raise_for_status().json()["access_token"])


async def concurrent_reversal(api, host_headers, gateway, host_key, claim_id):
    signed = []
    for _ in range(2):
        approval = await api.post(
            "/cas/confirmations", headers=host_headers,
            json={"attention_id": ATTENTION, "claim_id": claim_id},
        )
        signed.append(approval.raise_for_status().json()["access_token"])
    assert signed[0] != signed[1]
    async with (
        client(gateway, host_key, signed[0]) as first,
        client(gateway, host_key, signed[1]) as second,
    ):
        await catalog(first, {"reverse_transaction"})
        receipts = await asyncio.gather(*(
            call(c, "reverse_transaction", {"claim_id": claim_id}) for c in (first, second)
        ))
        recovered = await call(first, "reverse_transaction", {"claim_id": claim_id})
    assert recovered == receipts[0] == receipts[1] == {
        "reversal_id": "EXT-0001", "amount": "899.00", "currency": "PEN",
    }
    return receipts[0]


async def verify_opa_outage(stack):
    mocks, server, gateway, keys, password = stack
    async with httpx.AsyncClient(base_url=mocks, trust_env=False, timeout=15) as api:
        token = await login(api, keys["HOST_MOCKS"], password)
        async with client(gateway, keys["HOST_GATEWAY"], token) as peer:
            headers = service_headers(keys["HOST_GATEWAY"], token) | {
                "X-Attention-Id": ATTENTION, "Accept": "application/json, text/event-stream",
                "Mcp-Session-Id": peer.transport.get_session_id(),
                "MCP-Protocol-Version": peer.initialize_result.protocolVersion,
            }
            response = await api.post(gateway, headers=headers, json={
                "jsonrpc": "2.0", "id": 105, "method": "tools/call",
                "params": {"name": "get_transactions", "arguments": {}},
            })
            assert response.status_code == 503 and response.json()["code"] == "dependency_unavailable"
        async with client(server, keys["GATEWAY_SERVER"], token) as direct:
            assert len((await call(direct, "get_transactions", {}))["transactions"]) == 2
        print("OPA unavailable: gateway denied the request (503); CAS, Server and bank reachable")


async def verify(stack, bench):
    mocks, server, gateway, keys, password = stack
    async with httpx.AsyncClient(base_url=mocks, trust_env=False, timeout=10) as api:
        token = await login(api, keys["HOST_MOCKS"], password)
        host = service_headers(keys["HOST_MOCKS"], token)
        host_key = keys["HOST_GATEWAY"]
        init = {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                       "clientInfo": {"name": "fraud-test", "version": "1"}},
        }
        rpc_headers = service_headers(host_key, token) | {
            "X-Attention-Id": ATTENTION,
            "Accept": "application/json, text/event-stream",
        }
        bypass = await api.post(server, headers=rpc_headers, json=init)
        assert bypass.status_code == 401, bypass.status_code
        forbidden = await api.post(
            "/cas/consents", headers=host, json={"attention_id": "ATT-02",
                "pair": {"original_id": "MOV-2001", "disputed_id": "MOV-2002"}},
        )
        assert forbidden.status_code == 403
        print("CAS: rejected bad login and unassigned attention; accepted A01 / ATT-01")
        async with (
            client(gateway, host_key, token) as peer,
            client(server, keys["GATEWAY_SERVER"], token) as direct,
        ):
            listed = await catalog(peer, ORDINARY)
            assert listed == await catalog(direct, ORDINARY)
            print("MCP (advisor regression): 6 ordinary tools; schemas and annotations preserved")
            original = (await call(peer, "get_transactions", {}))["transactions"]
            assert len(original) == 2 and {t["amount"] for t in original} == {"-899.00"}
            match = await call(peer, "detect_duplicates", {"transactions": original})
            candidate, = match["candidates"]
            pair = candidate["pair"]
            assert pair == {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}
            assert candidate["seconds_apart"] == 8
            proof = await call(peer, "verify_payment", {"pair": pair})
            assert proof["verdict"] == "confirmed"
            evidence = {"pair": pair, "verification_id": proof["verification_id"]}
            summary = await call(peer, "summarize_case", evidence)
            assert summary["source"] == "mock" and summary["summary"]
            claim_input = evidence | {"summary": summary["summary"]}
            await expect_denied(peer, "create_claim", claim_input, "consent_required")
            print("MCP: candidate 8 s, payment confirmed, mock summary, no consent denied")

            if bench:
                from measure_stack import measure

                read_auth = await ledger_headers(api, keys["SERVER_MOCKS"], token)
                await measure(api, read_auth, direct, peer, original)

            result = await api.post(
                "/cas/consents", headers=host, json={"attention_id": ATTENTION, "pair": pair}
            )
            consent = result.raise_for_status().json()["consent_ref"]
            async with client(gateway, host_key, token, consent=consent) as authorized:
                claim = await call(authorized, "create_claim", claim_input)
            assert claim == {"claim_id": "REC-0001", "status": "awaiting_confirmation"}
            claim_id = claim["claim_id"]
            await expect_denied(peer, "reverse_transaction", {"claim_id": claim_id}, -32003)
            assert (await call(peer, "get_transactions", {}))["transactions"] == original
            print("Bank: REC-0001, ordinary reversal denied, no credit")
            receipt = await concurrent_reversal(api, host, gateway, host_key, claim_id)
            notice = await call(peer, "notify_customer", {"claim_id": claim_id})
            assert notice == {"notification_id": "NOT-0001", "status": "sent"}

            read_auth = await ledger_headers(api, keys["SERVER_MOCKS"], token)
            ledger = (await api.get("/bank/transactions", headers=read_auth)).raise_for_status().json()
            rows = ledger["transactions"]
            assert len(rows) == 3 and all(t in rows for t in original)
            credit, = [row for row in rows if row["transaction_id"] == receipt["reversal_id"]]
            assert credit["amount"] == "899.00" and credit["currency"] == "PEN"
            print("Bank: two confirmations and one retry, one EXT-0001 for PEN 899.00, one notice")

        (await api.post("/cas/logout", headers=host, json={})).raise_for_status()
        denied = await api.get("/bank/transactions", headers=read_auth)
        assert denied.status_code == 401
        closed = await api.post(gateway, headers=rpc_headers, json=init)
        assert closed.status_code == 401, closed.status_code
        print("Logout: new MCP connection and bank request denied for revoked session")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", action="store_true", help="Check local latency budgets")
    parser.add_argument("--opa-outage", action="store_true", help="Repeat with only OPA unavailable")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O to check all assertions")
    with isolated_stack() as services:
        asyncio.run(verify(services, args.bench))
    if args.opa_outage:
        with isolated_stack(opa_outage=True) as services:
            asyncio.run(verify_opa_outage(services))
    print("PASS: native offline integration (PR-02/03/04)")
