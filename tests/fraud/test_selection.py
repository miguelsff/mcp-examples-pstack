"""Selección de una compra en una conversación con el entorno local de fraude."""
from dataclasses import replace

import pytest
from fastapi.responses import JSONResponse

from bank import charges
from customer_stack import chat as chat
from customer_stack import customers as customers

pytestmark = pytest.mark.asyncio
MESSAGES = "/api/chat/messages"


@pytest.fixture
def bank_entries():
    entries = charges()
    for color, shop, day, ids in [
        ("Verde", "Tienda Verde 24", 11, ("MOV-2001", "MOV-2002")),
        ("Azul", "Tienda Azul 46", 12, ("MOV-2003", "MOV-2004")),
    ]:
        for tx in ids:
            entries[tx] = replace(
                entries[tx], merchant_id=color, merchant_name=shop,
                posted_at=entries[tx].posted_at.replace(day=day),
            )
    return entries


def assert_only_green_checked(customers, reply):
    assert reply.status_code == 200
    assert "distintas" in reply.json()["message"]
    assert customers.calls == ["get_transactions", "detect_duplicates", "verify_payment", "summarize_case"]
    # El resumen vuelve a contrastar la referencia del procesador para el mismo par.
    assert customers.payment_pairs and all(
        pair == {"original_id": "MOV-2001", "disputed_id": "MOV-2002"}
        for pair in customers.payment_pairs
    )
    assert customers.foundry_requests == [("GET", "", 0)]


@pytest.mark.parametrize("answer", ["verde", "Tienda Verde 24", "El 11/10/2025", "2025-10-11", "S/ 35"])
async def test_clarify_before_checking_only_the_green_pair(chat, customers, answer):
    async with chat("cliente-b") as client:
        start = await client.post(MESSAGES, json={"text": "Me cobraron dos veces"})
        cid = start.json()["conversation_id"]
        assert "importe" in start.json()["message"]
        assert customers.calls == ["get_transactions", "detect_duplicates"]
        assert not customers.payment_pairs
        reply = await client.post(MESSAGES, json={"conversation_id": cid, "text": answer})
        assert reply.json()["conversation_id"] == cid
        assert_only_green_checked(customers, reply)


async def test_ambiguous_or_conflicting_answers_keep_the_same_question(chat, customers):
    async with chat("cliente-b") as client:
        start = await client.post(MESSAGES, json={"text": "Me cobraron dos veces"})
        question = start.json()
        cid = question["conversation_id"]
        for text in (
            "Tienda", "Roja", "S/ 36", "S/ 35 o S/ 45,50",
            "Azul, S/ 35", "S/ 35 en Tienda Roja", "Verde el 12/10/2025", "Azul 35",
            "S/ 35 el 2025-10-12", "S/ 35 o S/ 50", "MOV-2001",
            "S/ 35 o 45", "No fue en Tienda Verde",
            "S/ 35 con tarjeta terminada en 4521",
        ):
            reply = await client.post(MESSAGES, json={"conversation_id": cid, "text": text})
            assert reply.json() == question, text
            assert customers.calls == ["get_transactions", "detect_duplicates"]
            assert not customers.payment_pairs
        reply = await client.post(MESSAGES, json={
            "conversation_id": cid, "text": "S/ 35 en Tienda Verde el 11/10/2025",
        })
        assert_only_green_checked(customers, reply)


def configure_scenario(customers, phrases):
    customers.overrides["/foundry/scenarios"] = JSONResponse({"scenarios": [{
        "name": "compra", "messages": phrases, "tools": [
            {"name": "get_transactions"},
            {"name": "detect_duplicates", "arguments": {"transactions": "${get_transactions.transactions}"}},
        ],
    }]})


async def test_configured_conflicting_description_never_selects_the_only_pair(chat, customers):
    phrases = [
        "Me cobraron dos veces en 7 Eleven por S/ 899",
        "Me cobraron dos veces en «Tienda Azul» por S/ 899",
        "Me cobraron dos veces por $35",
        "Me cobraron dos veces por $899",
        "Me cobraron dos veces con tarjeta terminada en 6184",
    ]
    configure_scenario(customers, phrases)
    async with chat() as client:
        for phrase in phrases:
            customers.calls.clear()
            question = await client.post(MESSAGES, json={"text": phrase})
            assert "comercio" in question.json()["message"], phrase
            assert "proposal_id" not in question.json()
            assert customers.calls == ["get_transactions", "detect_duplicates"]
            assert not customers.payment_pairs


async def test_one_compatible_pair_from_a_configured_description_needs_no_clarification(chat, customers):
    phrase = "Me cobraron dos veces en Tienda Verde S/ 35 el 11/10/2025"
    conflict = "Me cobraron dos veces en Tienda 46 por S/ 35"
    configure_scenario(customers, [phrase, conflict])
    async with chat("cliente-b") as client:
        reply = await client.post(MESSAGES, json={"text": phrase})
        assert_only_green_checked(customers, reply)
        customers.calls.clear()
        customers.payment_pairs.clear()
        question = await client.post(MESSAGES, json={"text": conflict})
        assert "comercio" in question.json()["message"]
        assert customers.calls == ["get_transactions", "detect_duplicates"]
        assert not customers.payment_pairs
