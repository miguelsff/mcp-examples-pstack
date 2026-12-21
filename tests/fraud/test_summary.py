"""Resumen por MCP y por chat contra los servicios locales compartidos."""
import re

import httpx
import pytest
from fastapi.responses import JSONResponse

from customer_stack import chat as chat
from customer_stack import customers as customers
from mcp_host.shared.errors import Failure

pytestmark = pytest.mark.asyncio
MESSAGES = "/api/chat/messages"
MODEL = "/foundry/summary"
A = {"pair": {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}, "verification_id": "VER-0001"}
B = {"pair": {"original_id": "MOV-2001", "disputed_id": "MOV-2002"}, "verification_id": "VER-0002"}
UNRESOLVED = {"pair": {"original_id": "MOV-2003", "disputed_id": "MOV-2004"}}


async def review(client, amount):
    initial = await client.post(MESSAGES, json={"text": "Me cobraron dos veces"})
    return await client.post(MESSAGES, json={
        "conversation_id": initial.json()["conversation_id"], "text": amount,
    })


async def test_model_cannot_turn_insufficient_evidence_into_a_duplicate(chat, customers):
    customers.overrides[MODEL] = JSONResponse({"summary": "El procesador confirmó un cobro duplicado."})
    async with chat("cliente-b") as client:
        reply = await review(client, "S/ 45,50")
    assert customers.calls == ["get_transactions", "detect_duplicates", "verify_payment", "summarize_case"]
    assert reply.status_code == 503
    assert reply.json() == {"code": "upstream_unavailable"}
    assert [path for path, _ in customers.received].count(MODEL) == 1


@pytest.mark.parametrize("username,arguments,meaning", [
    ("cliente-a", A, "una sola compra"),
    ("cliente-b", B, "compras distintas|compras diferentes"),
    ("cliente-b", UNRESOLVED, "falta evidencia|no se puede determinar"),
])
async def test_summary_origin_and_verdict_over_mcp(customers, username, arguments, meaning):
    actor = await customers.login(username)
    async with customers.host.connect(actor) as tools:
        result = await tools.call("summarize_case", arguments)
    assert result["source"] == "mock"
    assert re.search(meaning, result["summary"], re.I)
    assert [path for path, _ in customers.received].count(MODEL) == 1


async def test_server_denies_another_customers_pair_before_exchange(customers):
    customers.overrides["/opa/decision"] = JSONResponse({"allow": True})
    actor = await customers.login("cliente-b")
    async with customers.host.connect(actor) as tools:
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("summarize_case", A)
    assert [r[0] for r in customers.requests] == ["/cas/exchange/mcp", "/cas/context"]
    assert not customers.bank_reads and not customers.payment_pairs


@pytest.mark.parametrize("changes", [
    {"card_id": "CARD-0002"}, {"amount": "-12.00"}, {"merchant_id": "MER-02"}, {"currency": "EUR"},
])
async def test_bank_must_return_a_coherent_authorized_pair(customers, changes):
    actor = await customers.login("cliente-a")
    async with customers.host.connect(actor) as tools:
        movements = await tools.call("get_transactions", {})
        movements["transactions"][0].update(changes)
        customers.overrides["/bank/transactions"] = JSONResponse(movements)
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("summarize_case", A)
    assert not customers.payment_pairs
    assert MODEL not in [path for path, _ in customers.received]


@pytest.mark.parametrize("arguments", [
    B | {"verification_id": "VER-0001"}, UNRESOLVED | {"verification_id": "VER-0002"},
])
async def test_reference_must_match_the_exact_pair_even_when_inconclusive(customers, arguments):
    actor = await customers.login("cliente-b")
    async with customers.host.connect(actor) as tools:
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("summarize_case", arguments)
    assert customers.payment_pairs == [arguments["pair"]]
    assert MODEL not in [path for path, _ in customers.received]


async def test_model_only_selects_wording_without_receiving_transaction_details(customers):
    actor = await customers.login("cliente-a")
    async with customers.host.connect(actor) as tools:
        summary = await tools.call("summarize_case", A)
    assert "899.00" in summary["summary"]
    payload, = customers.summary_requests
    assert payload.keys() == {"prompt", "choices"}
    assert len(payload["choices"]) == 2
    for private in ("MOV-", "VER-", "CARD-", "CUS-", "MER-", "Electro", "899", "2025", "4521"):
        assert private not in str(payload)


@pytest.mark.parametrize("invalid", [
    {}, {"summary": None}, {"summary": 7}, {"summary": "Se registró un reclamo."},
    {"summary": "Se verificaron dos compras diferentes.", "source": "foundry"},
])
async def test_invalid_model_reply_is_a_single_execution_error(customers, invalid):
    actor = await customers.login("cliente-b")
    customers.overrides[MODEL] = JSONResponse(invalid)
    async with customers.host.connect(actor) as tools:
        with pytest.raises(Failure, match="upstream_unavailable"):
            await tools.call("summarize_case", B)
    assert len(customers.summary_requests) == 1


@pytest.mark.parametrize("customers", [{"SERVER_LLM__TIMEOUT_SECONDS": "0.1"}], indirect=True)
async def test_chat_does_not_replace_a_timed_out_summary(chat, customers, caplog):
    customers.delay[MODEL] = .4
    async with chat("cliente-b") as client:
        reply = await review(client, "S/ 35")
    assert reply.status_code == 503 and reply.json() == {"code": "upstream_unavailable"}
    assert len(customers.summary_requests) == 1
    assert any("operation=summarize_case" in line and "classification=transient" in line
               for line in caplog.messages)


@pytest.mark.parametrize("amount,meaning", [
    ("S/ 35", "compras distintas|compras diferentes"),
    ("S/ 45,50", "falta evidencia|no se puede determinar"),
])
async def test_read_only_chat_ends_with_a_sourced_summary(chat, customers, amount, meaning):
    actor = await customers.login("cliente-b")
    async with customers.host.connect(actor) as tools:
        before = await tools.call("get_transactions", {})
        customers.calls.clear()
        async with chat("cliente-b") as client:
            reply = (await review(client, amount)).json()
            repeated = await client.post(MESSAGES, json={
                "conversation_id": reply["conversation_id"], "text": "Acepto",
            })
        assert repeated.json() == reply
        assert reply.keys() == {"conversation_id", "message"}
        assert re.search(meaning, reply["message"], re.I)
        assert "Foundry simulado" in reply["message"]
        assert "reclamo" not in reply["message"].lower()
        assert customers.calls == ["get_transactions", "detect_duplicates", "verify_payment", "summarize_case"]
        assert not any(path.startswith(("/cas/consents", "/bank/claims")) for path, _ in customers.received)
        assert await tools.call("get_transactions", {}) == before


async def test_confirmed_chat_explains_the_evidence_before_requesting_consent(chat, customers):
    async with chat("cliente-a") as client:
        reply = (await client.post(MESSAGES, json={"text": "Me cobraron dos veces"})).json()
    assert re.search("una sola compra", reply["message"], re.I)
    assert "Foundry simulado" in reply["message"]
    assert reply["proposal_id"]
    assert "create_claim" not in customers.calls


async def test_inconclusive_payment_stops_even_when_customer_can_register(chat, customers):
    customers.overrides["/payments/verify"] = JSONResponse({"verdict": "inconclusive"})
    async with chat("cliente-a") as client:
        reply = (await client.post(MESSAGES, json={"text": "Me cobraron dos veces"})).json()
    assert "proposal_id" not in reply and "result" not in reply
    assert "reclamo" not in reply["message"].lower()
    assert re.search("falta evidencia|no se puede determinar", reply["message"], re.I)


async def test_confirmed_payment_is_not_a_write_permission(chat, customers):
    customers.overrides["/payments/verify"] = JSONResponse({"verdict": "confirmed", "verification_id": "VER-B"})
    async with chat("cliente-b") as client:
        reply = (await review(client, "S/ 35")).json()
    assert re.search("una sola compra", reply["message"], re.I)
    assert "reclamo" not in reply["message"].lower()
    assert "proposal_id" not in reply and "result" not in reply
    assert customers.calls == ["get_transactions", "detect_duplicates", "verify_payment", "summarize_case"]


@pytest.mark.parametrize("second", [
    {"verdict": "confirmed", "verification_id": "VER-0002"},
    {"verdict": "distinct", "verification_id": "VER-0001"},
    {"verdict": "inconclusive", "verification_id": "VER-0001"},
])
async def test_direct_summary_revalidates_by_default_even_after_verifying_the_same_pair(customers, second):
    actor = await customers.login("cliente-a")
    async with customers.host.connect(actor) as tools:
        await tools.call("verify_payment", {"pair": A["pair"]})
        customers.overrides["/payments/verify"] = JSONResponse(second)
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("summarize_case", A | {"expected_verdict": "confirmed"})
    assert customers.payment_pairs == [A["pair"], A["pair"]]
    assert not customers.summary_requests


async def test_explicit_handoff_uses_the_documented_metadata_key(customers):
    actor = await customers.login("cliente-a")
    async with httpx.AsyncClient(trust_env=False) as http:
        session = await customers.channel_session(http, actor)
        await session.call("verify_payment", {"pair": A["pair"]})
        response = await session.rpc(
            "tools/call", name="summarize_case", arguments=A, _meta={"demo.local/usePreviousResult": True},
        )
    assert "una sola compra" in response.json()["result"]["structuredContent"]["summary"].lower()
    assert customers.payment_pairs == [A["pair"]]


async def test_previous_verification_cannot_support_another_pair_of_the_same_customer(customers):
    actor = await customers.login("cliente-b")
    async with customers.host.connect(actor) as tools:
        await tools.call("verify_payment", {"pair": B["pair"]})
        wrong_pair = UNRESOLVED | {"verification_id": B["verification_id"]}
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("summarize_case", wrong_pair, use_previous=True)
    assert customers.payment_pairs == [B["pair"], UNRESOLVED["pair"]]
    assert not customers.summary_requests


@pytest.mark.parametrize("changes", [
    {"verification_id": "VER-0002"},
    {"expected_verdict": "distinct"},
    {"expected_verdict": "inconclusive"},
])
async def test_reference_and_verdict_must_match_the_verified_pair(customers, changes):
    actor = await customers.login("cliente-a")
    async with customers.host.connect(actor) as tools:
        await tools.call("verify_payment", {"pair": A["pair"]})
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("summarize_case", A | {"expected_verdict": "confirmed"} | changes, use_previous=True)
    assert customers.payment_pairs == [A["pair"]]
    assert not customers.summary_requests
    assert "create_claim" not in customers.calls


async def test_summary_cannot_reuse_evidence_after_an_intervening_tool(customers):
    actor = await customers.login("cliente-a")
    async with customers.host.connect(actor) as tools:
        await tools.call("verify_payment", {"pair": A["pair"]})
        await tools.call("get_transactions", {})
        customers.overrides["/payments/verify"] = JSONResponse({"verdict": "inconclusive"})
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("summarize_case", A, use_previous=True)
    assert customers.payment_pairs == [A["pair"], A["pair"]]
    assert not customers.summary_requests


async def test_only_the_next_summary_in_the_same_mcp_session_can_use_the_check(customers):
    actor = await customers.login("cliente-a")
    async with customers.host.connect(actor) as first, customers.host.connect(actor) as second:
        await first.call("verify_payment", {"pair": A["pair"]})
        customers.overrides["/payments/verify"] = JSONResponse({"verdict": "distinct", "verification_id": "OTHER"})
        with pytest.raises(Failure, match="forbidden"):
            await second.call("summarize_case", A, use_previous=True)
        report = await first.call("summarize_case", A | {"expected_verdict": "confirmed"}, use_previous=True)
        assert "una sola compra" in report["summary"].lower()
        with pytest.raises(Failure, match="forbidden"):
            await first.call("summarize_case", A, use_previous=True)
    assert customers.payment_pairs == [A["pair"]] * 3
    assert len(customers.summary_requests) == 1


@pytest.mark.parametrize("customers", [{
    "SERVER_CLIENTS__TIMEOUT_SECONDS": "0.2", "SERVER_LLM__TIMEOUT_SECONDS": "2",
}], indirect=True)
async def test_model_can_have_a_longer_timeout_than_other_dependencies(customers):
    customers.delay[MODEL] = .5
    actor = await customers.login("cliente-a")
    async with customers.host.connect(actor) as tools:
        report = await tools.call("summarize_case", A)
    assert report["source"] == "mock"
    assert len(customers.summary_requests) == 1
