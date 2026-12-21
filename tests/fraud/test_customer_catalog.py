"""Contratos MCP observados por los clientes del canal."""
import json
import os

import httpx
import pytest
import yaml

from checks import assert_call_blocked, assert_public_metadata
from customer_stack import ROOT, customer_services, serve
from customer_stack import customers as customers
from gateway import Session

pytestmark = pytest.mark.asyncio

READS = {"get_transactions", "detect_duplicates", "verify_payment", "summarize_case"}


async def connect(http, stack, actor):
    session = Session(http, {
        "Authorization": "Bearer " + actor.bearer, "X-Attention-Id": actor.attention_id,
        "X-Service-Authorization": os.environ["FRAUD_HOST_GATEWAY_TOKEN"],
        "Accept": "application/json, text/event-stream",
    }, stack.gateway)
    await session.initialize()
    return session


async def test_customers_discover_only_their_contracts(customers):
    path = ROOT / "contracts/fraud/tools.v1.json"
    contract = json.loads(path.read_text(encoding="utf-8"))["tools"]
    assert len(contract) == 5
    assert {tool["name"] for tool in contract} == READS | {"create_claim"}
    async with httpx.AsyncClient(trust_env=False) as http:
        for name, expected in [("cliente-a", READS | {"create_claim"}), ("cliente-b", READS)]:
            client = await connect(http, customers, await customers.login(name))
            tools = await client.tools()
            assert len(tools) == len(expected)
            assert {tool["name"] for tool in tools} == expected
            for tool in tools:
                spec, = [entry for entry in contract if entry["name"] == tool["name"]]
                assert_public_metadata(
                    tool, name=spec["name"], title=spec["title"],
                    description=spec["description"], annotations=spec["annotations"],
                )
                assert tool["inputSchema"] == spec["inputSchema"]
                assert tool["outputSchema"] == spec["outputSchema"]


PAIR_A = {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}
PAIR_B = {"original_id": "MOV-2001", "disputed_id": "MOV-2002"}


async def assert_blocked(session, pair, forwarded, proof=None):
    if proof:
        session.headers["X-Consent-Ref"] = proof
    await assert_call_blocked(session, "create_claim", {"pair": pair}, forwarded)
    session.headers.pop("X-Consent-Ref", None)


@pytest.mark.parametrize("dimension", ["published", "missing", "roles", "applications", "environments"])
async def test_revoke_and_restore_access_in_the_same_sessions(tmp_path, monkeypatch, dimension):
    from mcp_server.server import create_app

    publication = tmp_path / "publication.yaml"
    policy = tmp_path / "access.yaml"
    for dest, source in [
        (publication, "mcp-gateway/config/publication.yaml"), (policy, "mocks/opa/access.yaml"),
    ]:
        text = (ROOT / source).read_text(encoding="utf-8")
        assert yaml.safe_load(text)["tools"].keys() == READS | {"create_claim"}
        dest.write_text(text, encoding="utf-8")
    paths = {"GATEWAY_SECURITY__PUBLICATION_FILE": str(publication), "OPA_POLICY_FILE": str(policy)}
    async with customer_services(tmp_path, monkeypatch, overrides=paths) as (stack, socket):
        server = create_app()
        forwarded = []

        async def observed(scope, receive, send):
            if scope["type"] == "http" and scope["method"] == "POST":
                forwarded.append(scope["path"])
            await server(scope, receive, send)

        async with serve(observed, socket), httpx.AsyncClient(trust_env=False) as http:
            actor = await stack.login("cliente-a")
            a = await connect(http, stack, actor)
            b = await connect(http, stack, await stack.login("cliente-b"))
            proof = await stack.cas.consent(actor, PAIR_A)
            assert {tool["name"] for tool in await a.tools()} == READS | {"create_claim"}
            assert {tool["name"] for tool in await b.tools()} == READS
            assert forwarded
            await assert_blocked(b, PAIR_B, forwarded)

            path = publication if dimension == "published" else policy
            original = path.read_text(encoding="utf-8")
            config = yaml.safe_load(original)
            if dimension == "missing":
                del config["tools"]["create_claim"]
            else:
                config["tools"]["create_claim"][dimension] = False if dimension == "published" else ["other"]
            path.write_text(yaml.safe_dump(config), encoding="utf-8")
            await assert_blocked(a, PAIR_A, forwarded, proof)
            await assert_blocked(b, PAIR_B, forwarded)
            for client in a, b:
                assert {tool["name"] for tool in await client.tools()} == READS

            path.write_text(original, encoding="utf-8")
            assert {tool["name"] for tool in await a.tools()} == READS | {"create_claim"}
            assert {tool["name"] for tool in await b.tools()} == READS
            a.headers["X-Consent-Ref"] = proof
            result = await a.call("create_claim", {"pair": PAIR_A})
            assert result["result"]["structuredContent"]["claim_id"] == "REC-0001"
