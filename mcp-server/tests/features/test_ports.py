"""Las operaciones de negocio se pueden ejecutar sin CAS, SDK ni transporte."""
import pytest

from mcp_server.features.create_claim.handler import handle as register
from mcp_server.features.create_claim.schemas import Claim, ClaimRequest
from mcp_server.features.summarize_case.handler import handle as summarize
from mcp_server.features.summarize_case.schemas import Case
from mcp_server.features.verify_payment.handler import handle as verify
from mcp_server.features.verify_payment.schemas import Payment
from mcp_server.shared.errors import Failure
from mcp_server.shared.llm.client import Source
from mcp_server.shared.models.transaction import Model, Transaction, TransactionPair, Transactions, Verification

pytestmark = pytest.mark.anyio
PAIR = TransactionPair(original_id="original", disputed_id="disputed")


class Processor:
    async def verify(self, pair: TransactionPair) -> Verification:
        assert pair == PAIR
        return Verification(verdict="confirmed", verification_id="ok")


async def test_check_only_needs_a_payment_processor():
    evidence = await verify(Payment(pair=PAIR), Processor())
    assert evidence.verdict == "confirmed" and evidence.verification_id == "ok"


class LostResponse:
    async def claim[T: Model](self, request: ClaimRequest, response: type[T]) -> T:
        raise Failure("upstream_unavailable", transient=True)


async def test_missing_bank_reply_does_not_create_a_receipt():
    with pytest.raises(Failure, match="outcome_unknown") as failed:
        await register(ClaimRequest(pair=PAIR), LostResponse(), response=Claim)
    assert failed.value.transient


class Purchase(Processor):
    products = frozenset({"card"})

    async def read_pair(self, pair: TransactionPair) -> Transactions:
        return Transactions(transactions=[
            Transaction(
                transaction_id=entry, card_id="card", merchant_id="shop", merchant_name="Shop",
                amount="-17.00", currency="PEN", status="posted", posted_at="2025-01-01T00:00:00Z",
            ) for entry in (pair.original_id, pair.disputed_id)
        ])

    async def choose_summary(self, choices: tuple[str, ...]) -> tuple[str, Source]:
        return choices[0], "mock"


async def test_summary_reconciles_the_evidence_and_adds_the_amount_locally():
    result = await summarize(Case(pair=PAIR, verification_id="ok"), Purchase())
    assert result.summary == "Se confirmaron dos cargos de S/ 17.00 para una sola compra."
    assert result.source == "mock"
