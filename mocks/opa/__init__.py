from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from cas.models import Assignment, Decision, Failure, Operation, require

if TYPE_CHECKING:
    from bank import Ledger
    from cas import Token


@dataclass(frozen=True)
class Permission:
    scope: str
    delegated: tuple[str, ...]
    resource: Literal["pair", "claim_id"] | None = None
    purpose: Literal["session", "confirmation"] = "session"


PERMISSIONS = {
    "get_transactions": Permission("transactions:read", ("bank:read",)),
    "detect_duplicates": Permission("transactions:read", ()),
    "verify_payment": Permission("payments:verify", ("payments:verify",), "pair"),
    "summarize_case": Permission("cases:summarize", ("bank:read", "payments:verify"), "pair"),
    "create_claim": Permission("claims:create", ("bank:claims:create",), "pair"),
    "reverse_transaction": Permission(
        "transactions:reverse", ("bank:reverse", "bank:claims:read"), "claim_id", "confirmation"
    ),
    "notify_customer": Permission(
        "notifications:send", ("bank:claims:read", "messages:send", "messages:read"), "claim_id"
    ),
}
SESSION_SCOPE = " ".join(dict.fromkeys(
    ["tools:list"] + [p.scope for p in PERMISSIONS.values() if p.purpose == "session"]
))


def authorize(
    data: Operation, token: Token, account: Assignment, bank: Ledger, consent: str | None
) -> Permission:
    rule = PERMISSIONS.get(data.tool)
    if not rule or data.attention_id != account.attention:
        raise Failure()
    require(token.purpose == rule.purpose and rule.scope in token.scope.split())
    if isinstance(data, Decision) and data.action == "list":
        require(token.purpose == "confirmation" or "tools:list" in token.scope.split())
        require(consent is None and data.claim_id is None and data.pair is None)
        return rule
    require((data.pair is not None) == (rule.resource == "pair"))
    require((data.claim_id is not None) == (rule.resource == "claim_id"))
    if data.pair:
        require(bank.owns(account, data.pair))
    if data.claim_id:
        claim = bank.claim(account, data.claim_id)
        if rule.purpose == "confirmation":
            require(data.claim_id == token.claim_id)
            if not claim.receipt:
                require(bank.binding(claim) == token.binding())
    if data.tool != "create_claim":
        require(consent is None)
    return rule
