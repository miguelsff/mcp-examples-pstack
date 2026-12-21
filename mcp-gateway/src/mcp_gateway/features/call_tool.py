from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal, NotRequired, TypedDict

import yaml
from fastapi import HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints, TypeAdapter, ValidationError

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


class VerifiedPair(Verify):
    verification_id: NotRequired[Text]


class Summary(VerifiedPair):
    expected_verdict: NotRequired[Literal["confirmed", "distinct", "inconclusive"]]


class Claim(VerifiedPair):
    summary: NotRequired[Text]


class ClaimReference(TypedDict):
    claim_id: Text


class Publication(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    published: bool = False
    scope: Text | None = None
    purpose: Literal["session", "confirmation"] = "session"
    validation: Literal["dates", "transactions", "pair", "summary", "claim", "reference"] | None = None
    consent: bool = False

    def granted(self, identity: Identity) -> bool:
        return self.published and identity.purpose == self.purpose and (
            self.scope is None or self.scope in identity.scope.split(" ")
        )


class Publications(BaseModel):
    tools: dict[Text, Publication]


class PublicationLoader(yaml.SafeLoader):
    # YAML 1.1 also treats yes and on as true; neither is an explicit publication.
    bool_values = {"true": True, "false": False}


def publications(path: Path) -> dict[str, Publication]:
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=PublicationLoader)
        return Publications.model_validate(data).tools
    except (OSError, KeyError, ValueError, yaml.YAMLError):
        return {}


VALIDATORS: dict[str, TypeAdapter] = {
    "dates": TypeAdapter(Dates),
    "transactions": TypeAdapter(Detect),
    "pair": TypeAdapter(Verify),
    "summary": TypeAdapter(Summary),
    "claim": TypeAdapter(Claim),
    "reference": TypeAdapter(ClaimReference),
}


def validation_context(rule: Publication, arguments: dict, identity: Identity) -> dict:
    if not isinstance(arguments, dict):
        raise HTTPException(422, "invalid_input")
    if rule.validation is None:
        return {}
    try:
        args = VALIDATORS[rule.validation].validate_python(arguments, strict=True, extra="forbid")
    except ValidationError:
        raise HTTPException(422, "invalid_input") from None
    if "pair" in args and args["pair"]["original_id"] == args["pair"]["disputed_id"]:
        raise HTTPException(422, "invalid_input")
    if args.get("date_from", date.min) > args.get("date_to", date.max):
        raise HTTPException(422, "invalid_input")
    if isinstance(identity, Confirmation) and args.get("claim_id") != identity.claim_id:
        raise HTTPException(403, "forbidden")
    return {key: args[key] for key in ("pair", "claim_id") if key in args}


async def authorize_call(policy: Policy, identity: Identity, params: dict):
    name = params.get("name")
    if not isinstance(name, str) or params.keys() - {"name", "arguments", "_meta"}:
        raise HTTPException(422, "invalid_input")
    rule = publications(policy.settings.publication_file).get(name)
    if not rule or not rule.granted(identity):
        raise HTTPException(403, "forbidden")
    consent = "x-consent-ref" in policy.headers
    if consent and not rule.consent:
        raise HTTPException(403, "forbidden")
    context = validation_context(rule, params.get("arguments", {}), identity)
    await policy.introspect(identity, **(context if consent else {}))
    if rule.consent and not consent:
        raise HTTPException(403, "consent_required")
    if not await policy.allows("call", name, **context):
        raise HTTPException(403, "forbidden")
