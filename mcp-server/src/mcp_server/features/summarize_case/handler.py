from decimal import Decimal

from pydantic.experimental.missing_sentinel import MISSING

from mcp_server.features.ports import CaseSummary
from mcp_server.shared.errors import Failure
from mcp_server.shared.models.transaction import Transaction

from .schemas import Case, Summary


async def handle(request: Case, call: CaseSummary) -> Summary:
    disputed = await authorized_charge(request, call)
    verdict = "inconclusive"
    if request.verification_id is not MISSING:
        evidence = await call.verify(request.pair)
        if request.verification_id != evidence.verification_id:
            raise Failure("forbidden")
        verdict = evidence.verdict
    if request.expected_verdict is not MISSING and request.expected_verdict != verdict:
        raise Failure("forbidden")
    text, source = await call.choose_summary(summaries(verdict))
    symbol = "S/" if disputed.currency == "PEN" else disputed.currency
    amount = f"{symbol} {disputed.amount.removeprefix('-')}"
    return Summary(summary=text.replace("{importe}", amount), source=source)


async def authorized_charge(request: Case, call: CaseSummary) -> Transaction:
    pair = request.pair
    movements = await call.read_pair(pair)
    charges = {
        tx.transaction_id: tx for tx in movements.transactions
        if tx.card_id in call.products and tx.status == "posted" and Decimal(tx.amount) < 0
    }
    if len(movements.transactions) != 2 or {pair.original_id, pair.disputed_id} != charges.keys():
        raise Failure("forbidden")
    original, disputed = charges[pair.original_id], charges[pair.disputed_id]
    if (original.card_id, original.merchant_id, original.currency, original.amount) != (
        disputed.card_id, disputed.merchant_id, disputed.currency, disputed.amount,
    ):
        raise Failure("forbidden")
    return disputed


def summaries(verdict: str) -> tuple[str, str]:
    if verdict == "confirmed":
        return (
            "Se confirmaron dos cargos de {importe} para una sola compra.",
            "Una sola compra generó dos cargos de {importe}.",
        )
    if verdict == "distinct":
        return (
            "Los cargos corresponden a compras distintas.",
            "Se verificaron dos compras diferentes.",
        )
    return (
        "Los cargos requieren revisión. Falta evidencia para confirmar una duplicidad.",
        "Aún no se puede determinar si hubo un cobro duplicado.",
    )
