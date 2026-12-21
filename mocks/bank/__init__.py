from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
from secrets import token_urlsafe

import payments
from cas.models import ASSIGNMENTS, Assignment, Failure, Pair, Registration, require


@dataclass(frozen=True)
class Transaction:
    transaction_id: str
    card_id: str
    merchant_id: str
    merchant_name: str
    amount: Decimal
    posted_at: datetime
    currency: str = "PEN"
    status: str = "posted"


def charges() -> dict[str, Transaction]:
    rows = [
        ("MOV-1002", "CARD-0001", "MER-01", "Electro Perú", "-899.00", "18:25:00"),
        ("MOV-1007", "CARD-0001", "MER-01", "Electro Perú", "-899.00", "18:25:08"),
        ("MOV-2001", "CARD-0002", "MER-02", "Comercio Demo", "-35.00", "11:30:00"),
        ("MOV-2002", "CARD-0002", "MER-02", "Comercio Demo", "-35.00", "11:30:12"),
        ("MOV-2003", "CARD-0002", "MER-02", "Comercio Demo", "-45.50", "12:15:00"),
        ("MOV-2004", "CARD-0002", "MER-02", "Comercio Demo", "-45.50", "12:15:45"),
    ]
    return {
        tx: Transaction(tx, card, merchant, name, Decimal(amount),
                        datetime.fromisoformat(f"2025-10-11T{hour}-05:00"))
        for tx, card, merchant, name, amount, hour in rows
    }


class Status(StrEnum):
    PENDING = "pending_review"
    DISTINCT = "resolved_no_duplicate"
    CONFIRMED = "awaiting_confirmation"
    REVERSED = "reversed"


@dataclass
class Claim:
    claim_id: str
    customer: str
    pair: Pair
    status: Status = Status.PENDING
    verification_id: str | None = None
    summary: str | None = None
    receipt: dict | None = None


class Ledger:
    def __init__(self, *, products: dict[str, set[str]] | None = None,
                 entries: dict[str, Transaction] | None = None):
        self._products = products if products is not None else {
            account.customer: {account.card} for account in ASSIGNMENTS.values()
        }
        self._entries = charges() if entries is None else entries.copy()
        self._claims: dict[str, Claim] = {}
        self._by_pair: dict[tuple[str, frozenset[str]], Claim] = {}
        self._credits: dict[str, Transaction] = {}
        self._recipients: dict[str, str] = {}

    def products(self, account: Assignment) -> frozenset[str]:
        return frozenset(self._products.get(account.customer, ()))

    def owns(self, account: Assignment, pair: Pair) -> bool:
        cards = self.products(account)
        return all(
            (entry := self._entries.get(tx)) is not None
            and entry.card_id in cards and entry.amount < 0 and entry.status == "posted"
            for tx in pair.ids
        )

    def transactions(self, account: Assignment, start: date, end: date, pair: Pair | None):
        if start > end:
            raise Failure("invalid_input", 422)
        cards = self.products(account)
        return [
            tx for tx in self._entries.values()
            if tx.card_id in cards and start <= tx.posted_at.date() <= end
            and (pair is None or tx.transaction_id in pair.ids)
        ]

    def claim(self, account: Assignment, claim_id: str) -> Claim:
        claim = self._claims.get(claim_id)
        if not claim or claim.customer != account.customer or not self.owns(account, claim.pair):
            raise Failure()
        return claim

    @property
    def claim_count(self) -> int:
        return len(self._claims)

    def register(self, account: Assignment, data: Registration, *, confirmed_only: bool) -> dict:
        require(self.owns(account, data.pair))
        evidence = payments.verify(data.pair)
        if confirmed_only:
            if evidence is None:
                raise Failure("upstream_unavailable", 503)
            require(evidence.verdict == "confirmed" and bool(evidence.verification_id))
            require(data.verification_id in (None, evidence.verification_id))
        key = account.customer, data.pair.ids
        if key not in self._by_pair:
            claim = Claim(f"REC-{len(self._claims) + 1:04}", account.customer, data.pair)
            self._by_pair[key] = self._claims[claim.claim_id] = claim
        claim = self._by_pair[key]
        if claim.status == Status.PENDING:
            if (
                evidence and evidence.verification_id
                and (confirmed_only or data.verification_id == evidence.verification_id)
            ):
                claim.verification_id = evidence.verification_id
                claim.status = {
                    "confirmed": Status.CONFIRMED,
                    "distinct": Status.DISTINCT,
                    "inconclusive": Status.PENDING,
                }[evidence.verdict]
            claim.summary = data.summary
        return {"claim_id": claim.claim_id, "status": claim.status}

    def binding(self, claim: Claim) -> dict:
        evidence = payments.verify(claim.pair)
        if (
            claim.status != Status.CONFIRMED
            or evidence is None
            or evidence.verdict != "confirmed"
            or evidence.verification_id != claim.verification_id
            or evidence.duplicate not in claim.pair.ids
        ):
            raise Failure("claim_not_reversible", 409)
        charge = self._entries[evidence.duplicate]
        return {
            "claim_id": claim.claim_id, "transaction_id": charge.transaction_id,
            "amount": str(-charge.amount), "currency": charge.currency,
        }

    def reverse(self, claim: Claim, binding: dict, used: bool) -> dict:
        if used:
            raise Failure("claim_not_reversible", 409)
        if claim.receipt:
            return claim.receipt
        if self.binding(claim) != binding:
            raise Failure("claim_not_reversible", 409)
        charge = self._entries[binding["transaction_id"]]
        if charge.transaction_id in self._credits or charge.amount >= 0:
            raise Failure("claim_not_reversible", 409)
        credit = replace(
            charge, transaction_id=f"EXT-{len(self._credits) + 1:04}", amount=-charge.amount,
            posted_at=datetime.now(timezone(timedelta(hours=-5))),
        )
        self._entries[credit.transaction_id] = self._credits[charge.transaction_id] = credit
        claim.receipt = {
            "reversal_id": credit.transaction_id,
            "amount": str(credit.amount),
            "currency": credit.currency,
        }
        claim.status = Status.REVERSED
        return claim.receipt

    def notification_context(self, claim: Claim) -> dict:
        if claim.customer not in self._recipients:
            self._recipients[claim.customer] = token_urlsafe(24)
        return {
            "recipient_ref": self._recipients[claim.customer],
            "template": claim.status,
            "template_data": claim.receipt or {},
        }
