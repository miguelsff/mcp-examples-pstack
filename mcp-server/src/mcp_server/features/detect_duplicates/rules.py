from collections import defaultdict, deque
from decimal import Decimal

from mcp_server.shared.models.transaction import Transaction, TransactionPair

from .schemas import Candidate


def find_duplicates(transactions: list[Transaction], window: int) -> list[Candidate]:
    groups = defaultdict(deque)
    seen_ids = set()
    candidates = []
    for current in sorted(transactions, key=lambda t: t.posted_at):
        amount = Decimal(current.amount)
        if current.status != "posted" or amount >= 0 or current.transaction_id in seen_ids:
            continue
        seen_ids.add(current.transaction_id)
        recent = groups[current.card_id, current.merchant_id, amount, current.currency]
        while recent and (current.posted_at - recent[0].posted_at).total_seconds() > window:
            recent.popleft()
        for previous in recent:
            seconds = (current.posted_at - previous.posted_at).total_seconds()
            candidates.append(Candidate(
                pair=TransactionPair(
                    original_id=previous.transaction_id,
                    disputed_id=current.transaction_id,
                ),
                seconds_apart=seconds,
                reasons=[
                    "Misma tarjeta, comercio, importe y moneda",
                    f"Diferencia de {seconds:g} segundos",
                ],
            ))
        recent.append(current)
    return candidates
