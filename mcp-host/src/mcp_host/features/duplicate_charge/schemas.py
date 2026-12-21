from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from mcp_host.shared.errors import Failure

Text = Annotated[str, Field(min_length=1)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
Credit = Annotated[str, Field(pattern=r"^(?:[1-9][0-9]*\.[0-9]{2}|0\.(?:0[1-9]|[1-9][0-9]))$")]
ClaimId = Annotated[str, Field(pattern=r"^REC-[0-9]+$")]
ReceiptId = Annotated[str, Field(pattern=r"^EXT-[0-9]+$")]
ClaimStatus = Literal["awaiting_confirmation", "resolved_no_duplicate", "pending_review", "reversed"]


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True, frozen=True)


class PublicResult(StrictModel):
    claim_id: ClaimId
    reversal_id: ReceiptId | None = None
    amount: Credit | None = None
    currency: Currency | None = None


class PublicMessage(StrictModel):
    conversation_id: Text
    message: Text
    proposal_id: Text | None = None
    result: PublicResult | None = None


class Transaction(StrictModel):
    transaction_id: Text
    card_id: Text
    merchant_id: Text
    merchant_name: Text
    amount: str = Field(pattern=r"^-?(0|[1-9][0-9]*)\.[0-9]{2}$")
    currency: Currency
    posted_at: Text
    status: Text


class Transactions(StrictModel):
    transactions: list[Transaction]


class Pair(StrictModel):
    original_id: Text
    disputed_id: Text

    @property
    def ids(self) -> frozenset[str]:
        return frozenset((self.original_id, self.disputed_id))


class Candidate(StrictModel):
    pair: Pair
    seconds_apart: float = Field(ge=0, le=60)
    reasons: list[Text] = Field(min_length=1)


class Candidates(StrictModel):
    candidates: list[Candidate]


class Verification(StrictModel):
    verdict: Literal["confirmed", "distinct", "inconclusive"]
    verification_id: Text | None = None


class Summary(StrictModel):
    summary: Text
    source: Literal["mock", "ollama", "foundry"]

    def message(self) -> str:
        origin = {"mock": "Foundry simulado", "ollama": "Ollama", "foundry": "Foundry"}[self.source]
        return f"{self.summary} Origen del resumen: {origin}."


class Claim(StrictModel):
    claim_id: ClaimId
    status: ClaimStatus


class Receipt(StrictModel):
    reversal_id: ReceiptId
    amount: Credit
    currency: Currency


class Notification(StrictModel):
    notification_id: Text
    status: Literal["sent"]


async def invoke[T: StrictModel](tools, action: str, args: dict, schema: type[T]) -> T:
    raw = await tools.call(action, args)
    try:
        return schema.model_validate(raw)
    except ValueError:
        if schema in (Claim, Receipt, Notification):
            raise Failure("outcome_unknown") from None
        raise Failure("upstream_unavailable") from None
