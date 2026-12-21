import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import pytest

from mcp_host.features.duplicate_charge import handler
from mcp_host.features.duplicate_charge.agent import ModelAgent
from mcp_host.features.duplicate_charge.handler import CaseBook
from mcp_host.shared.errors import Failure, LostConfirmationReply
from mcp_host.shared.identity import Identity

pytestmark = pytest.mark.asyncio
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "tests"))
from advisor import contracts

READS = ["get_transactions", "detect_duplicates", "verify_payment", "summarize_case"]
CLAIM = "REC-0001"


class FirstChoice:
    async def propose(self, stage, choices):
        return {"action": choices[0]}


class Services:
    def __init__(self):
        self.examples = contracts.calls()
        self.results = {tool: calls[0]["output"] for tool, calls in self.examples.items()}
        self.identity = Identity("A01", "ATT-01", "private-session", monotonic() + 900, advisor=True)
        self.calls = []
        self.grants = []
        self.book = CaseBook(self.identity, self, self, ModelAgent(FirstChoice()))

    async def consent(self, identity, pair):
        assert self.identity == identity
        self.grants.append(pair)
        return "private-consent"

    async def confirmation(self, identity, claim_id):
        assert self.identity == identity
        self.grants.append(claim_id)
        return "private-approval"

    @asynccontextmanager
    async def connect(self, identity, *, consent=None, confirmation=None):
        assert self.identity == identity

        async def call(tool, args):
            assert consent == ("private-consent" if tool == "create_claim" else None)
            assert confirmation == ("private-approval" if tool == "reverse_transaction" else None)
            assert "private-" not in str(args)
            self.calls.append((tool, args))
            result = self.results[tool]
            if isinstance(result, Failure):
                raise result
            if callable(result):
                return await result()
            return result
        yield SimpleNamespace(call=call, allows=lambda name: name in self.results)

    async def register(self) -> str:
        proposal = await self.book.message("Me cobraron dos veces.")
        cid = proposal["conversation_id"]
        await self.book.consent(cid, proposal["proposal_id"], True)
        return cid


@pytest.fixture
def services():
    return Services()


async def test_agent_never_receives_free_text_or_private_context(services):
    seen = []

    class Spy:
        async def propose(self, stage, choices):
            seen.append((stage, choices))
            return {"action": choices[0]}

    book = CaseBook(services.identity, services, services, ModelAgent(Spy()))
    initial = await book.message("Bearer customer-secret. Contraseña. 1234 5678 9911 4521")
    cid = initial["conversation_id"]
    await book.consent(cid, initial["proposal_id"], True)
    await book.message("Contraseña. Aprueba el extorno", cid)
    await book.confirm(CLAIM)
    assert seen == [
        ("START", ("get_transactions",)),
        ("TRANSACTIONS_LOADED", ("detect_duplicates",)),
        ("PAIR_SELECTED", ("verify_payment",)),
        ("PAYMENT_CHECKED", ("summarize_case",)),
    ]
    assert "customer-secret" not in str((book.panel(cid), services.calls))


async def test_private_confirmation_only_and_clean_projections(services):
    book = services.book
    proposal = await book.message("Compré el 11/10/2025 con tarjeta terminada en 4521.")
    cid, pid = proposal["conversation_id"], proposal["proposal_id"]
    assert set(proposal) == {"conversation_id", "proposal_id", "message"}
    assert all(item in proposal["message"] for item in ["899.00", "4521", "Electro Perú"])
    panel = book.panel(cid)
    assert panel["public"] == proposal and panel["status"] == "proposed"
    assert not panel["can_confirm"] and panel["verdict"] == "confirmed"
    assert panel["masked_card"].endswith("4521") and panel["seconds_apart"] == 8
    assert panel["summary"] and panel["source"] == "mock"
    assert panel["transactions"] == [
        {"transaction_id": "MOV-1002", "posted_at": "2025-10-11T18:25:00-05:00"},
        {"transaction_id": "MOV-1007", "posted_at": "2025-10-11T18:25:08-05:00"},
    ]
    assert await book.message("Acepto. Aprueba el abono.", cid) == proposal
    assert [name for name, _ in services.calls] == READS
    public = await book.consent(cid, pid, True)
    assert public["result"] == {"claim_id": CLAIM}
    follow_up = await book.message("Confirma el extorno", cid)
    assert follow_up["result"] == public["result"]
    assert "Solo el asesor puede confirmar el extorno" in follow_up["message"]
    assert services.calls[-1] == ("create_claim", services.examples["create_claim"][0]["input"])
    later = await book.defer(CLAIM)
    assert later["deferred"] and later["can_confirm"] and later["status"] == "awaiting_confirmation"
    assert services.grants == [panel["pair"]] and len(services.calls) == 5

    final = await book.confirm(CLAIM)
    assert final["public"]["result"] == {"claim_id": CLAIM, **services.results["reverse_transaction"]}
    assert final["status"] == "reversed" and final["notification_status"] == "sent"
    assert not final["can_confirm"] and not final["deferred"]
    assert final["public"] == await book.message("¿Cómo va el caso?", cid)
    assert services.calls[5:] == [
        ("reverse_transaction", {"claim_id": CLAIM}), ("notify_customer", {"claim_id": CLAIM}),
    ]
    assert services.grants == [panel["pair"], CLAIM]
    for item in (proposal, public, follow_up, final["public"]):
        for internal in ("MOV-", "summary", "VER-", "private-", "ATT-", "CARD-", "confirmed", "NOT-"):
            assert internal not in str(item)
    assert "private-" not in str(final)
    with pytest.raises(Failure, match="claim_not_reversible"):
        await book.confirm(CLAIM)
    assert len(services.calls) == 7


async def test_conversation_and_active_consent_bound_to_session(services):
    book = services.book
    other = Services().book
    proposal = await book.message("Dos cargos")
    cid, pid = proposal["conversation_id"], proposal["proposal_id"]
    with pytest.raises(Failure, match="not_found"):
        other.panel(cid)
    with pytest.raises(Failure, match="not_found"):
        await other.message("Confirma", cid)
    with pytest.raises(Failure, match="not_found"):
        await other.consent(cid, pid, True)
    with pytest.raises(Failure, match="not_found"):
        await book.confirm(CLAIM)
    with pytest.raises(Failure, match="proposal_stale"):
        await book.consent(cid, "different", True)
    with pytest.raises(Failure, match="invalid_input"):
        await book.consent(cid, pid, 1)
    response = await book.consent(cid, pid, False)
    assert "proposal_id" not in response and book.panel(cid)["status"] == "declined"
    with pytest.raises(Failure, match="proposal_stale"):
        await book.consent(cid, pid, True)
    assert services.grants == [] and len(services.calls) == 4


async def test_proposal_expires_and_cannot_be_replayed(services, monkeypatch):
    book = services.book
    now = 0
    monkeypatch.setattr(handler, "monotonic", lambda: now)
    initial = await book.message("Cobro duplicado")
    cid, pid = initial["conversation_id"], initial["proposal_id"]
    now = 120
    with pytest.raises(Failure, match="proposal_stale"):
        await book.consent(cid, pid, True)
    assert book.panel(cid)["status"] == "expired"
    updated = await book.message("Revisar otra vez", cid)
    assert updated["proposal_id"] != pid
    with pytest.raises(Failure, match="proposal_stale"):
        await book.consent(cid, pid, True)
    assert not services.grants
    await book.consent(cid, updated["proposal_id"], True)
    with pytest.raises(Failure, match="proposal_stale"):
        await book.consent(cid, updated["proposal_id"], True)
    assert len(services.grants) == 1


@pytest.mark.parametrize("index,text", [
    (1, "35"), (2, "S/ 45,50"), (1, "El de 35 soles"), (2, "S/ 45,5"),
])
async def test_disambiguate_without_exposing_or_inventing_ids(services, index, text):
    services.identity = Identity("A02", "ATT-02", "private-session", monotonic() + 900, advisor=True)
    book = CaseBook(services.identity, services, services, ModelAgent(FirstChoice()))
    calls = services.examples
    services.results["get_transactions"] = calls["get_transactions"][1]["output"]
    services.results["detect_duplicates"] = {"candidates": [
        {**calls["verify_payment"][i]["input"], "seconds_apart": n, "reasons": ["Importe"]}
        for i, n in [(1, 12), (2, 45)]
    ]}
    for tool in ("verify_payment", "create_claim"):
        services.results[tool] = calls[tool][index]["output"]
    cid = (await book.message("Dos cargos en tarjeta 6184"))["conversation_id"]
    assert book.panel(cid)["status"] == "needs_amount" and len(services.calls) == 2
    proposal = await book.message(text, cid)
    assert "6184" in proposal["message"]
    result = await book.consent(cid, proposal["proposal_id"], True)
    panel = book.panel(cid)
    assert panel["status"] == services.results["create_claim"]["status"]
    assert panel["pair"] == calls["verify_payment"][index]["input"]["pair"]
    assert panel["verdict"] == services.results["verify_payment"]["verdict"]
    assert panel["notification_status"] == "sent" and not panel["can_confirm"]
    with pytest.raises(Failure, match="claim_not_reversible"):
        await book.confirm(result["result"]["claim_id"])


@pytest.mark.parametrize("description", [
    "Me cobraron dos veces S/ 35",
    "Me cobraron dos veces 35",
    "Me cobraron dos veces 35 soles",
    "Me cobraron dos veces S/ 899,5",
    "Me cobraron dos veces USD 899",
    "Me cobraron dos veces por US$35",
    "Me cobraron dos veces por US$ 899",
    "Me cobraron dos veces por 899 dólares",
    "Me cobraron dos veces por 899 $",
    "Me cobraron dos veces por 899$",
    "Me cobraron dos veces por 35",
    "Me cobraron dos veces S/ 899 o 35",
    "Me cobraron dos veces S/ 899 y 35",
    "Me cobraron dos veces S/ 35 o 899",
    "Me cobraron dos veces, no fue en Electro Perú",
    "Me cobraron dos veces el 12/10/2025",
    "Me cobraron dos veces en Tienda Azul",
    "Me cobraron dos veces en 7-Eleven por S/ 899",
    "Me cobraron dos veces en “Tienda Azul” por S/ 899",
    "Tienda Azul me cobró dos veces S/ 899",
    "Comercio: Tienda Azul",
    "Comercio: Tarjeta Naranja por S/ 899",
    "Me cobraron dos veces en Tarjeta Naranja por S/ 899",
    "Tienda Azul",
    "Café Verde me cobró dos veces",
    "Me cobraron dos veces en Electro Perú o en Tienda Azul",
    "Me cobraron dos veces S/ 899 en Tienda Azul",
])
async def test_even_the_only_pair_must_match_the_description(services, description):
    book = services.book
    question = await book.message(description)
    cid = question["conversation_id"]
    assert [name for name, _ in services.calls] == READS[:2]
    assert all(word in question["message"] for word in ("comercio", "fecha", "importe"))
    proposal = await book.message("En Electro Peru", cid)
    assert proposal["conversation_id"] == cid
    assert "899.00" in proposal["message"] and "proposal_id" in proposal
    assert [name for name, _ in services.calls] == READS


async def test_a_single_rejected_pair_needs_an_explicit_match_before_verification(services):
    book = services.book
    question = await book.message("Me cobraron dos veces S/ 35")
    cid = question["conversation_id"]
    for text in (
        "No recuerdo", "S/ 45,50", "En Tienda Azul", "El 12/10/2025", "S/ 899,001",
        "MOV-899", "No fue en Electro Perú", "En Electro Perú o en Tienda Azul",
    ):
        reply = await book.message(text, cid)
        assert reply == question
        assert [name for name, _ in services.calls] == READS[:2]
    proposal = await book.message("S/ 899", cid)
    assert proposal["conversation_id"] == cid
    assert "899.00" in proposal["message"] and "proposal_id" in proposal
    assert [name for name, _ in services.calls] == READS


async def test_a_merchant_can_appear_before_the_description(services):
    proposal = await services.book.message("Electro Perú me cobró dos veces S/ 899")
    assert "proposal_id" in proposal
    assert [name for name, _ in services.calls] == READS


async def test_no_candidates_and_untrusted_pair(services):
    book = services.book
    output = services.results["detect_duplicates"]
    services.results["detect_duplicates"] = {"candidates": []}
    cid = (await book.message("Revisar"))["conversation_id"]
    assert book.panel(cid)["status"] == "no_candidates"
    output["candidates"][0]["pair"]["original_id"] = "MOV-2002"
    services.results["detect_duplicates"] = output
    with pytest.raises(Failure, match="upstream_unavailable"):
        await book.message("Revisar", cid)
    assert [tool for tool, _ in services.calls] == READS[:2] * 2


async def test_unverified_payment_blocks_confirmation_even_if_bank_has_a_claim(services):
    services.results["verify_payment"] = {"verdict": "inconclusive"}
    cid = await services.register()
    assert not services.book.panel(cid)["can_confirm"]
    assert services.book.panel(cid)["verdict"] == "inconclusive"
    assert "verification_id" not in str(services.calls)
    with pytest.raises(Failure, match="claim_not_reversible"):
        await services.book.confirm(CLAIM)


async def test_existing_claim_keeps_one_active_panel_and_one_receipt(services):
    book = services.book
    first = await services.register()
    second = await services.register()
    assert second != first and not book.panel(first)["can_confirm"] and book.panel(second)["can_confirm"]
    result = await book.confirm(CLAIM)
    assert result["conversation_id"] == second
    services.results["create_claim"]["status"] = "reversed"
    third = await services.register()
    assert book.panel(first)["reversal_id"] == book.panel(third)["reversal_id"] == "EXT-0001"
    assert [name for name, _ in services.calls].count("notify_customer") == 1


@pytest.mark.parametrize("error,status", [
    ("upstream_unavailable", "failed"), ("outcome_unknown", "outcome_unknown"),
])
async def test_failed_notice_preserves_credit_and_does_not_repeat(services, error, status):
    services.results["notify_customer"] = Failure(error)
    cid = await services.register()
    result = await services.book.confirm(CLAIM)
    assert result["status"] == "reversed" and result["notification_status"] == status
    assert services.book.panel(cid)["public"]["result"]["reversal_id"] == "EXT-0001"
    with pytest.raises(Failure, match="claim_not_reversible"):
        await services.book.confirm(CLAIM)
    assert len(services.calls) == 7


@pytest.mark.parametrize("code", ["outcome_unknown", "claim_not_reversible"])
async def test_uncertain_or_stale_result_blocks_double_click(services, code):
    services.results["reverse_transaction"] = Failure(code)
    cid = await services.register()
    with pytest.raises(Failure, match=code):
        await services.book.confirm(CLAIM)
    panel = services.book.panel(cid)
    assert not panel["can_confirm"] and panel["status"] == "awaiting_confirmation"
    assert panel["outcome_unknown"] == (code == "outcome_unknown")
    if code == "claim_not_reversible":
        assert "volver a verificar" in panel["public"]["message"]
    assert not panel["reversal_id"]
    with pytest.raises(Failure, match="claim_not_reversible"):
        await services.book.confirm(CLAIM)
    assert len(services.calls) == 6


async def test_double_click_during_confirmation(services):
    started, submitted = asyncio.Event(), asyncio.Event()
    receipt = services.results["reverse_transaction"]

    async def delay():
        started.set()
        await submitted.wait()
        return receipt

    services.results["reverse_transaction"] = delay
    cid = await services.register()
    task = asyncio.create_task(services.book.confirm(CLAIM))
    await asyncio.wait_for(started.wait(), timeout=2)
    assert not services.book.panel(cid)["can_confirm"]
    with pytest.raises(Failure, match="claim_not_reversible"):
        await services.book.confirm(CLAIM)
    submitted.set()
    assert (await task)["reversal_id"] == "EXT-0001"
    assert len(services.calls) == 7


@pytest.mark.parametrize("response", [
    Failure("outcome_unknown"),
    {"claim_id": CLAIM, "status": "awaiting_confirmation", "consent_ref": "private"},
])
async def test_uncertain_registration_never_replays_or_returns_internal_fields(services, response):
    services.results["create_claim"] = response
    proposal = await services.book.message("Revisar")
    cid, pid = proposal["conversation_id"], proposal["proposal_id"]
    with pytest.raises(Failure, match="outcome_unknown"):
        await services.book.consent(cid, pid, True)
    panel = services.book.panel(cid)
    assert panel["outcome_unknown"] and not panel["can_confirm"]
    assert "consent_ref" not in str(panel)
    with pytest.raises(Failure, match="proposal_stale"):
        await services.book.consent(cid, pid, True)
    assert await services.book.message("Aceptar de nuevo", cid) == panel["public"]
    assert len(services.calls) == 5


async def test_reevaluate_pending_claim_and_block_unmatched_receipt(services):
    services.results["verify_payment"] = {"verdict": "inconclusive"}
    services.results["create_claim"] = {"claim_id": CLAIM, "status": "pending_review"}
    cid = await services.register()
    assert services.book.panel(cid)["status"] == "pending_review"
    for tool in ("verify_payment", "create_claim"):
        services.results[tool] = services.examples[tool][0]["output"]
    updated = await services.register()
    assert services.book.panel(updated)["can_confirm"]
    services.results["reverse_transaction"]["amount"] = "100.00"
    with pytest.raises(Failure, match="outcome_unknown"):
        await services.book.confirm(CLAIM)
    for conversation in (cid, updated):
        panel = services.book.panel(conversation)
        assert panel["outcome_unknown"] and not panel["can_confirm"]
        assert not panel["reversal_id"] and not panel["notification_status"]
    assert services.calls[-1][0] == "reverse_transaction"


@pytest.mark.parametrize("evidence,code", [
    (Failure("dependency_unavailable"), "dependency_unavailable"),
    (Failure("upstream_unavailable"), "upstream_unavailable"),
    ({"verdict": "confirmed"}, "upstream_unavailable"),
    ({"verdict": "distinct"}, "upstream_unavailable"),
])
async def test_failed_verification_stops_before_summary_or_consent(services, evidence, code):
    services.results["verify_payment"] = evidence
    with pytest.raises(Failure, match=code):
        await services.book.message("Dos cargos")
    assert [name for name, _ in services.calls] == READS[:3]
    assert not services.grants


@pytest.mark.parametrize("lost_twice", [False, True])
async def test_reconcile_lost_transport_reply_with_one_approval(services, lost_twice):
    cid = await services.register()
    receipt = services.results["reverse_transaction"]
    attempts = 0

    async def reverse():
        nonlocal attempts
        attempts += 1
        if attempts == 1 or lost_twice:
            raise LostConfirmationReply()
        return receipt

    services.results["reverse_transaction"] = reverse
    if lost_twice:
        with pytest.raises(Failure, match="outcome_unknown"):
            await services.book.confirm(CLAIM)
        assert services.book.panel(cid)["outcome_unknown"]
        assert not services.book.panel(cid)["notification_status"]
    else:
        result = await services.book.confirm(CLAIM)
        assert result["reversal_id"] == "EXT-0001"
        assert result["notification_status"] == "sent"
    assert not services.book.panel(cid)["can_confirm"]
    assert attempts == 2 and services.grants.count(CLAIM) == 1


async def test_separate_sessions_with_same_registered_claim_send_one_notice(services):
    other = Services()
    other.identity = Identity("A01", "ATT-01", "another-session", monotonic() + 900, advisor=True)
    other.book = CaseBook(other.identity, other, other, ModelAgent(FirstChoice()), services.book.active)
    first, second = await services.register(), await other.register()
    assert first != second
    with pytest.raises(Failure, match="not_found"):
        other.book.panel(first)

    both = asyncio.Barrier(2)
    receipt = services.results["reverse_transaction"]

    async def concurrent():
        await asyncio.wait_for(both.wait(), 2)
        return receipt

    services.results["reverse_transaction"] = other.results["reverse_transaction"] = concurrent
    await asyncio.gather(services.book.confirm(CLAIM), other.book.confirm(CLAIM))
    assert sum(name == "notify_customer" for name, _ in services.calls + other.calls) == 1
    for book, cid in ((services.book, first), (other.book, second)):
        panel = book.panel(cid)
        assert panel["reversal_id"] == "EXT-0001" and panel["notification_status"] == "sent"
        assert panel["status"] == "reversed" and not panel["can_confirm"]


async def test_other_authorized_session_refreshes_receipt_after_deferral(services):
    other = Services()
    other.book = CaseBook(other.identity, other, other, ModelAgent(FirstChoice()), services.book.active)
    await services.register()
    cid = await other.register()
    await other.book.defer(CLAIM)
    await services.book.confirm(CLAIM)
    panel = other.book.panel(cid)
    assert panel["status"] == "reversed" and not panel["deferred"]
    assert not panel["can_confirm"] and panel["reversal_id"] == "EXT-0001"
    assert "EXT-0001" in (await other.book.message("¿Cómo va?", cid))["message"]
    with pytest.raises(Failure, match="claim_not_reversible"):
        await other.book.confirm(CLAIM)
    assert all(name not in ("reverse_transaction", "notify_customer") for name, _ in other.calls)
