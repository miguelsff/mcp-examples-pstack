import pytest
from fastapi.responses import JSONResponse

from customer_stack import customers as customers
from mcp_host.shared.errors import Failure

pytestmark = pytest.mark.asyncio

PAYMENTS = "/payments/verify"
PAIR_A = {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}


@pytest.mark.parametrize("user,subject,pair,expected", [
    ("cliente-a", "CUS-0001", PAIR_A, {"verdict": "confirmed", "verification_id": "VER-0001"}),
    ("cliente-b", "CUS-0002", {"original_id": "MOV-2001", "disputed_id": "MOV-2002"},
     {"verdict": "distinct", "verification_id": "VER-0002"}),
    ("cliente-b", "CUS-0002", {"original_id": "MOV-2003", "disputed_id": "MOV-2004"},
     {"verdict": "inconclusive"}),
])
async def test_processor_verdict_and_reference_reach_the_customer(customers, user, subject, pair, expected):
    actor = await customers.login(user)
    async with customers.host.connect(actor) as tools:
        assert await tools.call("verify_payment", {"pair": pair}) == expected
    _, context, exchange, payment = customers.requests
    assert context[:3] == ("/cas/context", subject, customers.gateway)
    assert exchange[:3] == ("/cas/exchange", subject, customers.gateway)
    assert payment == (PAYMENTS, subject, customers.mocks + "/payments", "payments:verify")


@pytest.mark.parametrize("customers", [{"SERVER_CLIENTS__PAYMENT_TIMEOUT_SECONDS": "0.1"}], indirect=True)
async def test_processor_timeout_is_a_single_failed_execution(customers, caplog):
    actor = await customers.login("cliente-a")
    customers.delay[PAYMENTS] = .4
    async with customers.host.connect(actor) as tools:
        with pytest.raises(Failure, match="upstream_unavailable"):
            await tools.call("verify_payment", {"pair": PAIR_A})
    assert [r[0] for r in customers.requests].count(PAYMENTS) == 1
    assert any("operation=verify_payment" in line and "classification=transient" in line
               for line in caplog.messages)


async def test_unknown_verdict_is_a_permanent_failure_without_private_details(customers, caplog):
    actor = await customers.login("cliente-a")
    customers.overrides[PAYMENTS] = JSONResponse({"verdict": "PRIVATE-DETAIL", "verification_id": "PRIVATE-ID"})
    async with customers.host.connect(actor) as tools:
        with pytest.raises(Failure, match="upstream_unavailable") as error:
            await tools.call("verify_payment", {"pair": PAIR_A})
    assert [r[0] for r in customers.requests].count(PAYMENTS) == 1
    assert "PRIVATE-" not in str(error.value) + caplog.text
    assert any("operation=verify_payment" in line and "classification=permanent" in line
               for line in caplog.messages)


@pytest.mark.parametrize("gateway_allows", [True, False])
@pytest.mark.parametrize("foreign_id", ["original_id", "disputed_id"])
async def test_foreign_charge_is_denied_before_exchange(customers, foreign_id, gateway_allows, caplog):
    actor = await customers.login("cliente-a")
    if gateway_allows:
        # Aun con una política permisiva, el Server debe consultar el contexto del par.
        customers.overrides["/opa/decision"] = JSONResponse({"allow": True})
    pair = PAIR_A | {foreign_id: "MOV-2001"}
    async with customers.host.connect(actor) as tools:
        with pytest.raises(Failure, match="forbidden") as error:
            await tools.call("verify_payment", {"pair": pair})
    paths = [r[0] for r in customers.requests]
    assert paths == (["/cas/exchange/mcp", "/cas/context"] if gateway_allows else ["/cas/exchange/mcp"])
    assert "MOV-2001" not in str(error.value) + caplog.text


async def test_unavailable_context_stops_before_exchange_and_payment(customers, caplog):
    actor = await customers.login("cliente-a")
    customers.overrides["/cas/context"] = JSONResponse({"internal": "PRIVATE-CONTEXT"}, status_code=503)
    async with customers.host.connect(actor) as tools:
        with pytest.raises(Failure, match="dependency_unavailable") as error:
            await tools.call("verify_payment", {"pair": PAIR_A})
    assert [r[0] for r in customers.requests] == ["/cas/exchange/mcp", "/cas/context"]
    assert "PRIVATE-CONTEXT" not in str(error.value) + caplog.text
