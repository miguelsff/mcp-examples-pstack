"""Contrato del chat contra el Gateway, el Server y Foundry local por HTTP."""
import os
from contextlib import asynccontextmanager

import httpx
import pytest
import pytest_asyncio
from fastapi.responses import JSONResponse

from customer_stack import customers as customers
from mcp_host.main import create_app

pytestmark = pytest.mark.asyncio
MESSAGES = "/api/chat/messages"
EXAMPLES = "/api/chat/examples"
FOUNDRY = "/foundry/scenarios"
ORIGIN = "http://127.0.0.1:8000"
READ = {"name": "get_transactions", "arguments": {"date_from": "2025-10-11"}}
DETECT = {"name": "detect_duplicates", "arguments": {"transactions": "${get_transactions.transactions}"}}
PHRASES = ["Dos cargos de prueba", "Comprobar la compra"]


def scenario(*tools):
    return {"name": "example", "messages": PHRASES, "tools": list(tools)}


@pytest_asyncio.fixture
async def chat(customers, monkeypatch):
    for key in tuple(os.environ):
        if key.startswith("HOST_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("HOST_SECURITY__CAS_URL", customers.mocks + "/cas")
    monkeypatch.setenv("HOST_MCP__GATEWAY_URL", customers.gateway)
    monkeypatch.setenv("HOST_LLM__MOCK_URL", customers.mocks + "/foundry")
    app = create_app()

    @asynccontextmanager
    async def session(username="cliente-a"):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN},
        ) as client:
            login = await client.post("/api/session", json={
                "username": username, "password": customers.passwords[username],
            })
            client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
            yield client

    async with app.router.lifespan_context(app):
        yield session


async def test_two_sessions_reach_the_same_pair_from_text_and_the_configured_button(chat, customers):
    customers.overrides[FOUNDRY] = JSONResponse({"scenarios": [scenario(READ, DETECT)]})
    async with chat() as first, chat() as second:
        buttons = (await second.get(EXAMPLES)).json()
        assert buttons == {"messages": PHRASES}
        for browser, text in [(first, "Dos cargos de prueba"), (second, buttons["messages"][1])]:
            customers.calls.clear()
            customers.bank_reads.clear()
            customers.payment_pairs.clear()
            reply = await browser.post(MESSAGES, json={"text": text})
            assert reply.status_code == 200
            assert "899.00" in reply.json()["message"]
            assert customers.calls == ["get_transactions", "detect_duplicates", "verify_payment", "summarize_case"]
            assert customers.payment_pairs[0] == {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}
            assert customers.bank_reads[0] == ("GET", "get_transactions", {"date_from": "2025-10-11"})


async def test_unknown_phrase_offers_the_available_examples_without_a_tool_call(chat, customers):
    async with chat() as client:
        reply = await client.post(MESSAGES, json={"text": "¿Cuánto saldo tengo? DATO-PRIVADO"})
        assert reply.status_code == 200
        data = reply.json()
        assert "modo simulado" in data["message"]
        assert data["examples"] == [
            "Me cobraron dos veces", "Tengo un cobro duplicado", "Veo dos cargos iguales",
        ]
        assert not customers.calls and not customers.bank_reads
        assert customers.foundry_requests == [("GET", "", 0)]
        chosen = await client.post(MESSAGES, json={
            "conversation_id": data["conversation_id"], "text": data["examples"][0],
        })
        assert "899.00" in chosen.json()["message"]


async def test_every_suggestion_fits_the_browser_limit_in_utf16_units(chat, customers):
    async with chat() as client:
        for size, status in [(498, 200), (499, 503)]:
            phrase = "a" * size + "💳"
            query = scenario(READ) | {"messages": [phrase]}
            customers.overrides[FOUNDRY] = JSONResponse({"scenarios": [query]})
            examples = await client.get(EXAMPLES)
            assert examples.status_code == status
            if status == 200:
                assert examples.json() == {"messages": [phrase]}


async def test_a_clarification_is_not_a_new_scenario_start(chat, customers):
    async with chat("cliente-b") as client:
        start = await client.post(MESSAGES, json={"text": "Me cobraron dos veces"})
        assert "importe" in start.json()["message"]
        cid = start.json()["conversation_id"]
        reply = await client.post(MESSAGES, json={"conversation_id": cid, "text": "S/ 35"})
        assert "distintas" in reply.json()["message"]
        assert customers.calls == ["get_transactions", "detect_duplicates", "verify_payment", "summarize_case"]
        assert customers.foundry_requests == [("GET", "", 0)]


async def test_empty_list_reaches_detection_but_no_payment_check(chat, customers):
    empty = {"name": "get_transactions", "arguments": {"date_to": "2000-01-01"}}
    customers.overrides[FOUNDRY] = JSONResponse({"scenarios": [scenario(empty, DETECT)]})
    async with chat() as client:
        reply = await client.post(MESSAGES, json={"text": PHRASES[0]})
        assert "No encontré" in reply.json()["message"]
        assert customers.calls == ["get_transactions", "detect_duplicates"]
        assert not customers.payment_pairs


@pytest.mark.parametrize("value", [
    "${get_transactions.missing}", "transaction", [12], "${get_transactions.transactions} ",
])
async def test_invalid_field_or_type_stops_before_the_second_call(chat, customers, value):
    broken = {"name": "detect_duplicates", "arguments": {"transactions": value}}
    customers.overrides[FOUNDRY] = JSONResponse({"scenarios": [scenario(READ, broken)]})
    async with chat() as client:
        reply = await client.post(MESSAGES, json={"text": PHRASES[0]})
        assert customers.calls == ["get_transactions"]
        assert reply.status_code == 503
        assert reply.json() == {"code": "upstream_unavailable"}


async def test_reference_cannot_reuse_a_previous_run_for_the_same_customer(chat, customers):
    customers.overrides[FOUNDRY] = JSONResponse({"scenarios": [scenario(READ, DETECT)]})
    async with chat() as client:
        reply = await client.post(MESSAGES, json={"text": PHRASES[0]})
        assert reply.status_code == 200 and "899.00" in reply.json()["message"]
        customers.calls.clear()
        customers.overrides[FOUNDRY] = JSONResponse({"scenarios": [scenario(DETECT)]})
        broken = await client.post(MESSAGES, json={"text": PHRASES[0]})
        assert broken.status_code == 503
        assert not customers.calls


async def test_failed_step_is_not_a_source_of_results(chat, customers):
    customers.overrides["/bank/transactions"] = JSONResponse({"transactions": []}, status_code=503)
    async with chat() as client:
        reply = await client.post(MESSAGES, json={"text": "Me cobraron dos veces"})
        assert reply.status_code == 503
        assert customers.calls == ["get_transactions"]
        assert len(customers.bank_reads) == 1


async def test_the_simulator_cannot_replace_the_customers_transactions_with_a_literal(chat, customers):
    fabricated = {"name": "detect_duplicates", "arguments": {"transactions": []}}
    customers.overrides[FOUNDRY] = JSONResponse({"scenarios": [scenario(READ, fabricated)]})
    async with chat() as client:
        reply = await client.post(MESSAGES, json={"text": PHRASES[0]})
        assert reply.status_code == 503
        assert "detect_duplicates" not in customers.calls


async def test_the_same_simulator_can_propose_just_an_authorized_query(chat, customers):
    query = scenario(READ) | {"messages": ["Consultar el día 11"]}
    customers.overrides[FOUNDRY] = JSONResponse({"scenarios": [query]})
    async with chat("cliente-b") as client:
        reply = await client.post(MESSAGES, json={"text": "Consultar el día 11"})
        assert reply.status_code == 200
        assert "consulta" in reply.json()["message"].lower()
        assert not {"proposal_id", "result"} & reply.json().keys()
        assert customers.calls == ["get_transactions"]


@pytest.mark.parametrize("name", ["verify_payment", "summarize_case", "create_claim", "notify_customer"])
async def test_a_plan_cannot_order_a_write_or_skip_selection(chat, customers, name):
    customers.overrides[FOUNDRY] = JSONResponse({"scenarios": [scenario(READ, {"name": name})]})
    async with chat() as client:
        reply = await client.post(MESSAGES, json={"text": PHRASES[1]})
        assert reply.status_code == 403
        assert not customers.calls


@pytest.mark.parametrize("proposals", [
    [scenario(READ, READ, DETECT)],
    [scenario(READ), scenario(READ, DETECT) | {"name": "other"}],
    [scenario(READ | {"if": "ok"})],
    [scenario(READ) | {"loop": 3}],
    [scenario(READ) | {"messages": ["   "]}],
])
async def test_bad_or_ambiguous_plans_cannot_start_a_review(chat, customers, proposals):
    customers.overrides[FOUNDRY] = JSONResponse({"scenarios": proposals})
    async with chat() as client:
        reply = await client.post(MESSAGES, json={"text": PHRASES[0]})
        assert reply.status_code == 503
        assert not customers.calls
