import json
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import pytest

from mcp_host.features.duplicate_charge import handler
from mcp_host.features.duplicate_charge.agent import ModelAgent
from mcp_host.features.duplicate_charge.handler import CaseBook
from mcp_host.shared.errors import Failure
from mcp_host.shared.identity import Identity

pytestmark = pytest.mark.asyncio

READS = ["get_transactions", "detect_duplicates", "verify_payment", "summarize_case"]
CLAIM = "REC-0001"


class FirstChoice:
    async def propose(self, stage, choices):
        return {"action": choices[0]}


class Services:
    def __init__(self):
        path = Path(__file__).resolve().parents[4] / "contracts/fraud/examples.v1.json"
        self.examples = json.loads(path.read_text(encoding="utf-8"))["calls"]
        self.results = {tool: calls[0]["output"] for tool, calls in self.examples.items()}
        self.identity = Identity("CUS-0001", "ATT-01", "private-session", monotonic() + 900, "session")
        self.calls = []
        self.grants = []
        self.book = CaseBook(self.identity, self, self, ModelAgent(FirstChoice()))

    async def consent(self, identity, pair):
        assert self.identity == identity
        self.grants.append(pair)
        return "private-consent"

    @asynccontextmanager
    async def connect(self, identity, *, consent=None):
        assert self.identity == identity

        async def call(tool, args, *, use_previous=False):
            assert consent == ("private-consent" if tool == "create_claim" else None)
            assert use_previous == (tool == "summarize_case")
            assert "private-" not in str(args)
            self.calls.append((tool, args))
            result = self.results[tool]
            if isinstance(result, Failure):
                raise result
            return result
        yield SimpleNamespace(call=call, allows=lambda name: name in self.results)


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
    follow_up = await book.message("Contraseña. ¿Y ahora?", cid)
    assert seen == [
        ("START", ("get_transactions",)),
        ("TRANSACTIONS_LOADED", ("detect_duplicates",)),
        ("PAIR_SELECTED", ("verify_payment",)),
        ("PAYMENT_CHECKED", ("summarize_case",)),
    ]
    assert "customer-secret" not in str((follow_up, services.calls))


async def test_only_explicit_consent_registers_a_claim_and_the_chat_ends_there(services):
    book = services.book
    proposal = await book.message("Compré el 11/10/2025 con tarjeta terminada en 4521.")
    cid, pid = proposal["conversation_id"], proposal["proposal_id"]
    assert set(proposal) == {"conversation_id", "proposal_id", "message"}
    assert all(item in proposal["message"] for item in ["899.00", "4521", "Electro Perú"])
    assert await book.message("Acepto. Registra el reclamo.", cid) == proposal
    assert [name for name, _ in services.calls] == READS
    public = await book.consent(cid, pid, True)
    assert public["result"] == {"claim_id": CLAIM}
    follow_up = await book.message("¿Qué pasó con mi reclamo?", cid)
    assert follow_up["result"] == public["result"]
    assert "en revisión" in follow_up["message"]
    assert services.calls[-1] == ("create_claim", services.examples["create_claim"][0]["input"])
    assert services.grants == [services.examples["create_claim"][0]["input"]["pair"]]
    assert len(services.calls) == 5


async def test_conversation_and_active_consent_bound_to_session(services):
    book = services.book
    other = Services().book
    proposal = await book.message("Dos cargos")
    cid, pid = proposal["conversation_id"], proposal["proposal_id"]
    with pytest.raises(Failure, match="not_found"):
        await other.message("Confirma", cid)
    with pytest.raises(Failure, match="not_found"):
        await other.consent(cid, pid, True)
    with pytest.raises(Failure, match="proposal_stale"):
        await book.consent(cid, "different", True)
    with pytest.raises(Failure, match="invalid_input"):
        await book.consent(cid, pid, 1)
    response = await book.consent(cid, pid, False)
    assert "proposal_id" not in response and "No registramos" in response["message"]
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
    services.identity = Identity("CUS-0002", "ATT-02", "private-session", monotonic() + 900, "session")
    book = CaseBook(services.identity, services, services, ModelAgent(FirstChoice()))
    calls = services.examples
    services.results["get_transactions"] = calls["get_transactions"][1]["output"]
    services.results["detect_duplicates"] = {"candidates": [
        {**calls["verify_payment"][i]["input"], "seconds_apart": n, "reasons": ["Importe"]}
        for i, n in [(1, 12), (2, 45)]
    ]}
    services.results["verify_payment"] = calls["verify_payment"][index]["output"]
    services.results["summarize_case"] = {"summary": "Revisión terminada.", "source": "mock"}
    del services.results["create_claim"]
    question = await book.message("Dos cargos en tarjeta 6184")
    assert "importe" in question["message"] and len(services.calls) == 2
    result = await book.message(text, question["conversation_id"])
    assert not {"result", "proposal_id"} & result.keys()
    assert [name for name, _ in services.calls] == READS
    assert services.calls[2][1] == calls["verify_payment"][index]["input"]
    assert not services.grants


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
    reply = await book.message("Revisar")
    cid = reply["conversation_id"]
    assert "No encontré" in reply["message"]
    output["candidates"][0]["pair"]["original_id"] = "MOV-2002"
    services.results["detect_duplicates"] = output
    with pytest.raises(Failure, match="upstream_unavailable"):
        await book.message("Revisar", cid)
    assert [tool for tool, _ in services.calls] == READS[:2] * 2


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
    reply = await services.book.message("¿Se registró?", cid)
    assert "No pudimos confirmar" in reply["message"]
    assert set(reply) == {"conversation_id", "message"}
    with pytest.raises(Failure, match="proposal_stale"):
        await services.book.consent(cid, pid, True)
    assert await services.book.message("Aceptar de nuevo", cid) == reply
    assert len(services.calls) == 5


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
