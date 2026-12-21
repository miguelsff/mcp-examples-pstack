from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, NotRequired, TypedDict

from fastapi import HTTPException
from pydantic import AfterValidator, StringConstraints, TypeAdapter, ValidationError

from mcp_gateway.shared.clients import Policy
from mcp_gateway.shared.security import Confirmation, Identity, Text


DateText = Annotated[
    str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"), AfterValidator(date.fromisoformat)
]


class Dates(TypedDict, total=False):
    date_from: DateText
    date_to: DateText


def timestamp(value: str) -> str:
    if datetime.fromisoformat(value).tzinfo is None:
        raise ValueError("Falta la zona horaria")
    return value


class Transaction(TypedDict):
    transaction_id: Text
    card_id: Text
    merchant_id: Text
    merchant_name: Text
    amount: Annotated[str, StringConstraints(pattern=r"^-?(0|[1-9][0-9]*)\.[0-9]{2}$")]
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    posted_at: Annotated[
        str,
        StringConstraints(pattern=r"^\d{4}-\d\d-\d\d[Tt]\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)$"),
        AfterValidator(timestamp),
    ]
    status: Text


class Detect(TypedDict):
    transactions: list[Transaction]


class Pair(TypedDict):
    original_id: Text
    disputed_id: Text


class Verify(TypedDict):
    pair: Pair


class Summary(Verify):
    verification_id: NotRequired[Text]


class Claim(Summary):
    summary: NotRequired[Text]


class ClaimReference(TypedDict):
    claim_id: Text


@dataclass(frozen=True)
class Permission:
    scope: str
    schema: TypeAdapter
    purpose: str = "session"

    def granted(self, identity: Identity) -> bool:
        return identity.purpose == self.purpose and self.scope in identity.scope.split(" ")


TOOLS = {
    "get_transactions": Permission("transactions:read", TypeAdapter(Dates)),
    "detect_duplicates": Permission("transactions:read", TypeAdapter(Detect)),
    "verify_payment": Permission("payments:verify", TypeAdapter(Verify)),
    "summarize_case": Permission("cases:summarize", TypeAdapter(Summary)),
    "create_claim": Permission("claims:create", TypeAdapter(Claim)),
    "reverse_transaction": Permission("transactions:reverse", TypeAdapter(ClaimReference), "confirmation"),
    "notify_customer": Permission("notifications:send", TypeAdapter(ClaimReference)),
}


async def authorize_call(policy: Policy, identity: Identity, params: dict):
    name = params.get("name")
    if not isinstance(name, str) or params.keys() - {"name", "arguments", "_meta"}:
        raise HTTPException(422, "invalid_input")
    if name not in TOOLS or not TOOLS[name].granted(identity):
        raise HTTPException(403, "forbidden")
    try:
        args = TOOLS[name].schema.validate_python(params.get("arguments", {}), strict=True, extra="forbid")
    except ValidationError:
        raise HTTPException(422, "invalid_input") from None
    if "pair" in args and args["pair"]["original_id"] == args["pair"]["disputed_id"]:
        raise HTTPException(422, "invalid_input")
    if args.get("date_from", date.min) > args.get("date_to", date.max):
        raise HTTPException(422, "invalid_input")
    if isinstance(identity, Confirmation) and args["claim_id"] != identity.claim_id:
        raise HTTPException(403, "forbidden")
    context = {key: args[key] for key in ("pair", "claim_id") if key in args}
    consent = "x-consent-ref" in policy.headers
    await policy.introspect(identity, **(context if consent else {}))
    if name == "create_claim" and not consent:
        raise HTTPException(403, "consent_required")
    if not await policy.allows("call", name, **context):
        raise HTTPException(403, "forbidden")
