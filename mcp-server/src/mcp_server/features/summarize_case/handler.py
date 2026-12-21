from decimal import Decimal

import httpx
from pydantic.experimental.missing_sentinel import MISSING

from mcp_server.features.context import DemoCall
from mcp_server.shared.security.identity import Failure

from .schemas import Case, Summary


async def handle(request: Case, call: DemoCall) -> Summary:
    pair = request.pair
    movements = await call.bank.transactions({}, pair)
    charges = {
        tx.transaction_id: tx for tx in movements.transactions
        if tx.status == "posted" and Decimal(tx.amount) < 0
    }
    if not {pair.original_id, pair.disputed_id} <= charges.keys():
        raise Failure("forbidden")
    original, disputed = charges[pair.original_id], charges[pair.disputed_id]
    verdict = "inconclusive"
    if request.verification_id is not MISSING:
        evidence = await call.payments.verify(pair)
        if request.verification_id == evidence.verification_id:
            verdict = evidence.verdict
        elif evidence.verdict != "inconclusive":
            raise Failure("forbidden")
    if (original.currency, original.amount) != (disputed.currency, disputed.amount):
        verdict = "inconclusive"
    symbol = "S/" if disputed.currency == "PEN" else disputed.currency
    choices = summaries(verdict, f"{symbol} {Decimal(disputed.amount).copy_abs()}")
    try:
        text = await call.llm.summarize(choices)
        if text in choices:
            return Summary(summary=text, source=call.llm.source)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, TimeoutError):
        pass
    return Summary(summary=choices[0], source="template")


def summaries(verdict: str, amount: str) -> tuple[str, str]:
    if verdict == "confirmed":
        return (
            f"El procesador confirmó dos cargos de {amount} para una sola compra. "
            "El segundo cargo requiere revisión del asesor.",
            f"Una sola compra generó dos cargos de {amount}. El asesor debe revisar el segundo.",
        )
    if verdict == "distinct":
        return (
            "El procesador confirmó que los cargos corresponden a compras distintas.",
            "El procesador verificó dos compras diferentes.",
        )
    return (
        "Los cargos requieren revisión. Falta evidencia para confirmar una duplicidad.",
        "Aún no se puede determinar si hubo un cobro duplicado.",
    )
