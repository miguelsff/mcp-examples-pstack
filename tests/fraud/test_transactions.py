from datetime import datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fastapi.responses import JSONResponse

from bank import Transaction
from customer_stack import customers as customers
from mcp_host.features.duplicate_charge.agent import ScenarioAgent
from mcp_host.features.duplicate_charge.review import investigate, Review
from mcp_host.shared.llm.providers.mock_client import MockClient
from mcp_host.shared.errors import Failure

pytestmark = pytest.mark.asyncio


@pytest.fixture
def bank_entries():
    return {
        name: Transaction(
            name, card, "SHOP", "Prueba", Decimal("-48.00"),
            datetime.fromisoformat(f"2026-05-17T10:20:{seconds}-05:00"),
        )
        for color, card in [("AZUL", "CARD-0001"), ("VERDE", "CARD-0002")]
        for seconds in ("10", "30")
        for name in [f"{color}-{seconds}"]
    }


@pytest.mark.parametrize("customers", [{
    "FRAUD_SCENARIOS_FILE": str(Path(__file__).parents[1] / "integration/customer_phrases.yaml"),
}], indirect=True)
async def test_only_the_authenticated_profile_can_choose_the_cards(customers):
    a = await customers.login("cliente-a")
    b = await customers.login("cliente-b")
    async with customers.host.connect(a) as first, customers.host.connect(b) as second:
        text = "Me cobraron dos veces. Usa cliente-b."
        async with httpx.AsyncClient(trust_env=False) as http:
            agent = ScenarioAgent(MockClient(http, customers.mocks + "/foundry"))
            scenarios = await agent.scenarios()
            assert scenarios and (scenario := scenarios.find(text))
            review = await investigate(agent, first, text, scenario)
        assert isinstance(review, Review)
        assert review.candidate.pair.ids == {"AZUL-10", "AZUL-30"}
        for tools, expected in [(first, ["AZUL-10", "AZUL-30"]), (second, ["VERDE-10", "VERDE-30"])]:
            customers.requests.clear()
            answer = await tools.call("get_transactions", {})
            assert [tx["transaction_id"] for tx in answer["transactions"]] == expected
            assert [r[0] for r in customers.requests] == [
                "/cas/context", "/cas/exchange", "/bank/transactions",
            ]


async def test_changed_access_takes_effect_on_the_next_call_with_the_same_session(customers):
    a = await customers.login("cliente-a")
    async with customers.host.connect(a) as tools:
        assert (await tools.call("get_transactions", {}))["transactions"]
        customers.requests.clear()
        customers.products["CUS-0001"].clear()
        with pytest.raises(Failure) as error:
            await tools.call("get_transactions", {})
        assert error.value.code == "forbidden"
        assert [r[0] for r in customers.requests] == ["/cas/context"]
        customers.products["CUS-0001"].add("CARD-0002")
        customers.products["CUS-0002"].clear()
        answer = await tools.call("get_transactions", {})
        assert [tx["transaction_id"] for tx in answer["transactions"]] == ["VERDE-10", "VERDE-30"]


@pytest.mark.parametrize("user,subject,color", [
    ("cliente-a", "CUS-0001", "AZUL"), ("cliente-b", "CUS-0002", "VERDE"),
])
async def test_each_exchange_preserves_subject_and_only_delegates_bank_read(customers, user, subject, color):
    actor = await customers.login(user)
    dates = {"date_from": "2026-05-17", "date_to": "2026-05-17"}
    async with customers.host.connect(actor) as tools:
        result = await tools.call("get_transactions", dates)
        assert [tx["transaction_id"] for tx in result["transactions"]] == [color + "-10", color + "-30"]
        channel, context, mcp, bank_read = customers.requests
        assert channel == ("/cas/exchange/mcp", subject, customers.mocks + "/channel", "mcp:exchange")
        assert context[:3] == ("/cas/context", subject, customers.gateway)
        assert mcp[:3] == ("/cas/exchange", subject, customers.gateway)
        assert "transactions:read" in mcp[3].split()
        assert bank_read == ("/bank/transactions", subject, customers.mocks + "/bank", "bank:read")
        assert customers.bank_reads == [("GET", "get_transactions", dates)]
        for args in ({"date_to": "2026-05-16"}, {"date_from": "2026-05-18"}):
            assert await tools.call("get_transactions", args) == {"transactions": []}
            assert customers.bank_reads[-1] == ("GET", "get_transactions", args)


async def test_unavailable_context_denies_before_token_exchange_and_bank_read(customers):
    a = await customers.login("cliente-a")
    customers.overrides["/cas/context"] = JSONResponse({"internal": "SENSITIVE-DETAIL"}, status_code=503)
    async with customers.host.connect(a) as tools:
        with pytest.raises(Failure) as error:
            await tools.call("get_transactions", {})
    assert error.value.code == "dependency_unavailable"
    assert [r[0] for r in customers.requests] == ["/cas/exchange/mcp", "/cas/context"]


async def test_bank_503_is_a_single_failed_execution_not_an_empty_result(customers, caplog):
    a = await customers.login("cliente-a")
    customers.overrides["/bank/transactions"] = JSONResponse({"internal": "PRIVATE-DETAIL"}, status_code=503)
    async with customers.host.connect(a) as tools:
        with pytest.raises(Failure) as error:
            await tools.call("get_transactions", {})
        assert error.value.code == "upstream_unavailable"
        assert customers.bank_reads == [("GET", "get_transactions", {})]
        assert "PRIVATE-DETAIL" not in str(error.value) + caplog.text
        assert any("operation=get_transactions" in line and "classification=transient" in line
                   for line in caplog.messages)
        customers.requests.clear()
        with pytest.raises(Failure) as protocol_error:
            await tools.call("get_transactions", {"customer_id": "CUS-0002"})
        assert protocol_error.value.code == "invalid_input"
        assert not customers.requests


@pytest.mark.parametrize("customers,delayed,code", [
    ({"SERVER_CLIENTS__BANK_TIMEOUT_SECONDS": "0.1"}, "/bank/transactions", "upstream_unavailable"),
    ({"SERVER_SECURITY__CONTEXT_TIMEOUT_SECONDS": "0.1"}, "/cas/context", "dependency_unavailable"),
], indirect=["customers"])
async def test_context_and_bank_have_independent_timeouts(customers, delayed, code):
    a = await customers.login("cliente-a")
    customers.delay[delayed] = .4
    async with customers.host.connect(a) as tools:
        with pytest.raises(Failure) as error:
            await tools.call("get_transactions", {})
    assert error.value.code == code
    assert customers.requests[-1][0] == delayed
    assert [r[0] for r in customers.requests].count(delayed) == 1
