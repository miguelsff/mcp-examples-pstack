"""Reclamos de clientes por chat y MCP contra el mismo banco simulado."""
import os
from time import time

import httpx
import pytest
from fastapi.responses import JSONResponse

import cas
from cas.models import ASSIGNMENTS
from customer_stack import chat as chat
from customer_stack import customers as customers
from gateway import Session
from mcp_host.shared.errors import Failure

pytestmark = pytest.mark.asyncio
MESSAGES = "/api/chat/messages"
CONSENT = "/api/chat/consent"
BANK = "/bank/claims"
PAIR = {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}
INVERTED = {"original_id": "MOV-1007", "disputed_id": "MOV-1002"}
CLAIM = {"claim_id": "REC-0001", "status": "awaiting_confirmation"}


async def proposal(client):
    reply = await client.post(MESSAGES, json={"text": "Me cobraron dos veces"})
    reply.raise_for_status()
    return {key: reply.json()[key] for key in ("conversation_id", "proposal_id")}


def paths(customers):
    return [path for path, _ in customers.received]


async def direct_claim(actor, pair, proof=None):
    """Llamada al Server con la credencial del Gateway, sin sus filtros."""
    async with httpx.AsyncClient(trust_env=False) as http:
        headers = {
            "Authorization": "Bearer " + actor.bearer, "X-Attention-Id": actor.attention_id,
            "X-Service-Authorization": os.environ["FRAUD_GATEWAY_SERVER_TOKEN"],
            "Accept": "application/json, text/event-stream",
        }
        session = Session(http, headers, os.environ["GATEWAY_PROXY__SERVER_URL"])
        opened = await session.rpc("initialize", protocolVersion="2025-11-25", capabilities={},
                                   clientInfo={"name": "test", "version": "1"})
        headers["MCP-Session-Id"] = opened.headers["MCP-Session-Id"]
        await session.rpc("notifications/initialized")
        if proof:
            headers["X-Consent-Ref"] = proof
        return await session.call("create_claim", {"pair": pair})


@pytest.mark.parametrize("reason", ["missing", "expired", "session", "selection"])
async def test_direct_server_requires_current_proof_for_session_and_pair(customers, monkeypatch, reason):
    actor = await customers.login("cliente-a")
    pair = PAIR
    proof = None if reason == "missing" else await customers.cas.consent(actor, PAIR)
    if reason == "session":
        actor = await customers.login("cliente-a")
    if reason == "selection":
        customers.products["CUS-0001"].add("CARD-0002")
        pair = {"original_id": "MOV-2001", "disputed_id": "MOV-2002"}
    if reason == "expired":
        monkeypatch.setattr(cas, "time", lambda: time() + 121)
    result = (await direct_claim(actor, pair, proof))["result"]
    assert result["isError"] and result["content"][0]["text"] == "consent_required"
    assert not {"/cas/context", "/cas/exchange", BANK}.intersection(paths(customers))
    assert customers.ledger.claim_count == 0


async def test_read_only_session_cannot_use_another_customers_proof(customers):
    actor = await customers.login("cliente-a")
    proof = await customers.cas.consent(actor, PAIR)
    other = await customers.login("cliente-b")
    assert (await direct_claim(other, PAIR, proof))["error"]["code"] == -32003
    assert not {"/cas/context", "/cas/exchange", BANK}.intersection(paths(customers))


async def test_direct_server_rechecks_both_charges_after_consent(customers):
    actor = await customers.login("cliente-a")
    customers.products["CUS-0001"].add("CARD-0002")
    pair = PAIR | {"disputed_id": "MOV-2002"}
    proof = await customers.cas.consent(actor, pair)
    customers.products["CUS-0001"].remove("CARD-0002")
    result = await direct_claim(actor, pair, proof)
    assert result["error"]["code"] == -32003
    assert "/cas/context" in paths(customers)
    assert not {"/cas/exchange", BANK}.intersection(paths(customers))


async def test_only_the_explicit_choice_for_this_offer_can_trigger_a_write(chat, customers):
    async with chat() as client, chat() as another:
        offer = await proposal(client)
        message = await client.post(MESSAGES, json={
            "conversation_id": offer["conversation_id"], "text": "Acepto registrar el reclamo.",
        })
        assert message.json()["proposal_id"] == offer["proposal_id"]
        assert (await client.post(CONSENT, json=offer)).status_code == 422
        choice = {**offer, "accepted": True}
        assert (await another.post(CONSENT, json=choice)).status_code == 404
        assert (await client.post(CONSENT, json=choice | {"pair": PAIR})).status_code == 422
        declined = await client.post(CONSENT, json={**offer, "accepted": False})
        assert declined.json().keys() == {"conversation_id", "message"}
        assert "no registramos" in declined.json()["message"].lower()
        assert (await client.post(CONSENT, json=choice)).status_code == 409
    assert "create_claim" not in customers.calls
    assert not {"/cas/consents", BANK}.intersection(paths(customers))
    assert customers.ledger.claim_count == 0


async def test_accepted_claim_is_the_same_for_the_reverse_order(chat, customers):
    async with chat() as client:
        offer = await proposal(client)
        assert BANK not in paths(customers) and "/cas/consents" not in paths(customers)
        customers.received.clear()
        registered = await client.post(CONSENT, json={**offer, "accepted": True})
        registered.raise_for_status()
        reply = registered.json()
        assert reply["result"] == {"claim_id": CLAIM["claim_id"]}
        assert CLAIM["claim_id"] in reply["message"] and "en revisión" in reply["message"]
        assert "proposal_id" not in reply
        followup = await client.post(MESSAGES, json={
            "conversation_id": offer["conversation_id"], "text": "¿Y ahora?",
        })
        assert followup.json() == reply
        assert "extorno" not in reply["message"].lower()

    actor = await customers.login("cliente-a")
    proof = await customers.cas.consent(actor, PAIR)
    async with customers.host.connect(actor, consent=proof) as tools:
        repeated = await tools.call("create_claim", {"pair": INVERTED, "verification_id": "VER-0001"})
    assert repeated == CLAIM
    assert customers.ledger.claim_count == 1
    assert [p for p in paths(customers) if p in ("/cas/context", BANK)] == ["/cas/context", BANK] * 2
    assert customers.calls[-2:] == ["create_claim", "create_claim"]


@pytest.mark.parametrize("customers", [{"SERVER_CLIENTS__BANK_TIMEOUT_SECONDS": "0.4"}], indirect=True)
async def test_lost_registration_reply_never_claims_success_or_retries(chat, customers, caplog):
    customers.reply_delay[BANK] = .9
    async with chat() as client:
        offer = await proposal(client)
        confirmation = {**offer, "accepted": True}
        reply = await client.post(CONSENT, json=confirmation)
        assert customers.ledger.claim(ASSIGNMENTS["A01"], "REC-0001").status == "awaiting_confirmation"
        assert reply.status_code == 503 and reply.json() == {"code": "outcome_unknown"}
        assert (await client.post(CONSENT, json=confirmation)).status_code == 409
        followup = await client.post(MESSAGES, json={
            "conversation_id": offer["conversation_id"], "text": "¿Se registró?",
        })
        assert followup.json().keys() == {"conversation_id", "message"}
        assert "no pudimos confirmar" in followup.json()["message"].lower()
        assert "REC-" not in followup.text
    assert paths(customers).count(BANK) == customers.calls.count("create_claim") == 1
    assert any("operation=create_claim" in line and "classification=transient" in line
               for line in caplog.messages)


async def test_customer_cannot_attach_foreign_evidence_to_an_approved_pair(customers):
    actor = await customers.login("cliente-a")
    proof = await customers.cas.consent(actor, PAIR)
    async with customers.host.connect(actor, consent=proof) as tools:
        with pytest.raises(Failure, match="forbidden"):
            await tools.call("create_claim", {"pair": PAIR, "verification_id": "VER-0002"})
    assert customers.ledger.claim_count == 0


async def test_customer_consent_does_not_replace_confirmed_evidence(customers):
    customers.products["CUS-0001"] = {"CARD-0002"}
    actor = await customers.login("cliente-a")
    pair = {"original_id": "MOV-2001", "disputed_id": "MOV-2002"}
    proof = await customers.cas.consent(actor, pair)
    assert (await direct_claim(actor, pair, proof))["error"]["code"] == -32003
    assert customers.ledger.claim_count == 0


async def test_server_never_returns_an_invalid_identifier_as_a_success(customers, caplog):
    actor = await customers.login("cliente-a")
    proof = await customers.cas.consent(actor, PAIR)
    customers.overrides[BANK] = JSONResponse(CLAIM | {"claim_id": "PRIVATE-DETAIL"})
    result = (await direct_claim(actor, PAIR, proof))["result"]
    assert result["isError"] and "structuredContent" not in result
    assert result["content"][0]["text"] == "outcome_unknown"
    assert "PRIVATE-DETAIL" not in str(result) + caplog.text
    assert paths(customers).count(BANK) == 1
