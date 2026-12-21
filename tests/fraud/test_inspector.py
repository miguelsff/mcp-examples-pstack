"""Un cliente MCP sin chat ni credenciales de servicio del Host."""
import asyncio
import os
import sys

import httpx
import pytest

from customer_stack import PAIR_A, PAIR_B, READS, ROOT, customers as customers
from gateway import Session

pytestmark = pytest.mark.asyncio


async def issue(stack, client, stdin):
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "dev.token", "--client", client, "--cas-port", str(httpx.URL(stack.mocks).port),
        cwd=ROOT, env={k: v for k, v in os.environ.items() if not k.startswith("FRAUD_")},
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, err = await process.communicate(stdin)
    return process.returncode, out, err


async def credential(stack, client):
    password = stack.passwords["cliente-" + client.lower()]
    code, out, err = await issue(stack, client, password.encode() + b"\n")
    assert code == 0 and not err
    return out.decode().strip()


async def connect(http, stack, client):
    session = Session(http, {
        "Authorization": "Bearer " + await credential(stack, client),
        "Accept": "application/json, text/event-stream",
    }, stack.gateway)
    await session.initialize()
    return session


@pytest.mark.parametrize("stdin", [b"incorrecta\n", b""])
async def test_no_credential_or_debug_output_on_failed_login(customers, stdin):
    code, out, err = await issue(customers, "B", stdin)
    assert code and not out
    assert b"No se obtuvo la credencial" in err
    assert b"incorrecta" not in err and b"Traceback" not in err


@pytest.mark.parametrize("client, expected, foreign", [
    ("B", ["MOV-2001", "MOV-2002", "MOV-2003", "MOV-2004"], PAIR_A),
    ("A", ["MOV-1002", "MOV-1007"], PAIR_B),
])
async def test_inspector_reads_only_own_data_without_chat(customers, client, expected, foreign):
    async with httpx.AsyncClient(trust_env=False) as http:
        peer = await connect(http, customers, client)
        names = READS if client == "B" else READS | {"create_claim"}
        assert {tool["name"] for tool in await peer.tools()} == names
        response = await peer.call("get_transactions", {})
        rows = response["result"]["structuredContent"]["transactions"]
        assert [row["transaction_id"] for row in rows] == expected
        denied = await peer.call("verify_payment", {"pair": foreign})
        assert denied["error"] == {"code": -32003, "message": "forbidden"}
        assert not customers.payment_pairs


@pytest.mark.parametrize("client", ["A", "B"])
async def test_same_contracts_as_channel_but_neither_session_nor_consent_is_shared(customers, client):
    async with httpx.AsyncClient(trust_env=False) as http:
        peer = await connect(http, customers, client)
        actor = await customers.login("cliente-" + client.lower())
        channel = await customers.channel_session(http, actor)
        assert await peer.tools() == await channel.tools()
        response = await peer.call("create_claim", {"pair": PAIR_A if client == "A" else PAIR_B})
        if client == "B":
            assert response["error"] == {"code": -32003, "message": "forbidden"}
        else:
            assert response["result"]["isError"]
            assert response["result"]["content"][0]["text"] == "consent_required"
            peer.headers["X-Consent-Ref"] = await customers.cas.consent(actor, PAIR_A)
            before = customers.received.copy()
            denied = await peer.call("create_claim", {"pair": PAIR_A})
            assert customers.received == before
            assert denied["error"] == {"code": -32003, "message": "forbidden"}
        assert "/bank/claims" not in {path for path, _ in customers.received}
        assert customers.ledger.claim_count == 0


async def test_inspector_cannot_correlate_a_call_with_a_host_trace(customers):
    async with httpx.AsyncClient(trust_env=False) as http:
        peer = await connect(http, customers, "A")
        peer.headers["X-Request-Id"] = "a" * 32
        customers.received.clear()
        response = await peer.rpc("tools/call", name="get_transactions", arguments={})
        assert response.json()["result"]["structuredContent"]["transactions"]
        assert "X-Gateway-Steps" not in response.headers
        assert "X-Server-Steps" not in response.headers
        # El Server puede asignar un identificador propio, nunca el que propuso el Inspector.
        assert customers.received and all(rid != peer.headers["X-Request-Id"] for _, rid in customers.received)


async def test_opa_uses_the_signed_application_for_list_call_and_exchange(customers, tmp_path, monkeypatch):
    policy = tmp_path / "access.yaml"
    policy.write_text("""tools:
  get_transactions:
    applications: [inspector]
    roles: [customer_read]
    environments: [test]
    scope: transactions:read
    delegated: ['bank:read']
  detect_duplicates:
    applications: [host]
    roles: [customer_read]
    environments: [test]
    scope: transactions:read
""", encoding="utf-8")
    monkeypatch.setenv("OPA_POLICY_FILE", str(policy))
    async with httpx.AsyncClient(trust_env=False) as http:
        peer = await connect(http, customers, "B")
        channel = await customers.channel_session(http, await customers.login("cliente-b"))
        peer.headers["X-Application"] = "host"
        assert [tool["name"] for tool in await peer.tools()] == ["get_transactions"]
        assert [tool["name"] for tool in await channel.tools()] == ["detect_duplicates"]
        assert (await peer.call("get_transactions", {}))["result"]["structuredContent"]["transactions"]
        assert (await peer.call("detect_duplicates", {"transactions": []}))["error"]["code"] == -32003
        peer.headers["X-Attention-Id"] = "ATT-01"
        assert (await peer.rpc("tools/list")).status_code == 403
        del peer.headers["X-Attention-Id"]
        peer.headers["X-Service-Authorization"] = "otra-aplicacion"
        assert (await peer.rpc("tools/list")).status_code == 401
        del channel.headers["X-Service-Authorization"]
        channel.headers["X-Application"] = "inspector"
        assert (await channel.rpc("tools/list")).status_code == 401


@pytest.mark.parametrize("customers", [{"FRAUD_INSPECTOR_TTL_SECONDS": "4"}], indirect=True)
@pytest.mark.parametrize("client, names, own_ids", [
    ("A", READS | {"create_claim"}, ["MOV-1002", "MOV-1007"]),
    ("B", READS, ["MOV-2001", "MOV-2002", "MOV-2003", "MOV-2004"]),
])
async def test_expiry_after_discovery_requires_new_credential_and_session(customers, client, names, own_ids):
    async with httpx.AsyncClient(trust_env=False) as http:
        peer = await connect(http, customers, client)
        assert {tool["name"] for tool in await peer.tools()} == names
        await asyncio.sleep(4)
        # El Inspector puede intentar reabrir el flujo antes de la siguiente llamada.
        stream = await http.get(customers.gateway, headers=peer.headers)
        assert stream.status_code == 401 and stream.json() == {"code": "invalid_credentials"}
        failed = await peer.rpc("tools/call", name="get_transactions", arguments={})
        assert failed.status_code == 401
        assert failed.json() == {"code": "invalid_credentials"}
        assert not customers.bank_reads
        peer.headers["Authorization"] = "Bearer " + await credential(customers, client)
        assert (await peer.rpc("tools/list")).json()["error"]["code"] == -32003
        del peer.headers["MCP-Session-Id"]
        await peer.initialize()
        assert {tool["name"] for tool in await peer.tools()} == names
        result = await peer.call("get_transactions", {})
        rows = result["result"]["structuredContent"]["transactions"]
        assert [row["transaction_id"] for row in rows] == own_ids
