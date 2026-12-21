from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.experimental.missing_sentinel import MISSING

Text = Annotated[str, Field(min_length=1)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$", min_length=3, max_length=3)]
Amount = Annotated[str, Field(
    pattern=r"^-?(0|[1-9][0-9]*)\.[0-9]{2}$",
    json_schema_extra={"not": {"pattern": r"\s"}},
)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Transaction(Model):
    transaction_id: Text
    card_id: Text
    merchant_id: Text
    merchant_name: Text
    amount: Amount
    currency: Currency
    posted_at: AwareDatetime
    status: Text

    @field_validator("posted_at", mode="before")
    @classmethod
    def require_timestamp(cls, value):
        if isinstance(value, datetime):
            return value
        if not isinstance(value, str) or value[10:11].lower() != "t" or value[16:17] != ":":
            raise ValueError("Se requiere una fecha y hora con zona horaria")
        return value


class TransactionPair(Model):
    """Los identificadores original_id y disputed_id deben ser distintos."""

    original_id: Text
    disputed_id: Text

    @model_validator(mode="after")
    def distinct(self):
        if self.original_id == self.disputed_id:
            raise ValueError("Se requieren dos movimientos distintos")
        return self


class ClaimRequest(Model):
    pair: TransactionPair
    verification_id: Text | MISSING = MISSING
    summary: Text | MISSING = MISSING


class Claim(Model):
    claim_id: Text = Field(pattern=r"^REC-[0-9]+$")
    status: Literal["awaiting_confirmation"]


class Verification(Model):
    verdict: Literal["confirmed", "distinct", "inconclusive"]
    verification_id: Text | MISSING = MISSING


class Transactions(Model):
    transactions: list[Transaction]
