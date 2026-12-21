from dataclasses import dataclass
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1)]


class Failure(Exception):
    def __init__(self, code: str = "forbidden", status: int = 403):
        self.code = code
        self.status = status


def require(condition: bool) -> None:
    if not condition:
        raise Failure()


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @model_validator(mode="after")
    def no_nulls(self) -> Self:
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Omite los campos sin valor")
        return self


class Pair(Input):
    original_id: Text
    disputed_id: Text

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if self.original_id == self.disputed_id:
            raise ValueError("Se requieren dos cargos distintos")
        return self

    @property
    def ids(self) -> frozenset[str]:
        return frozenset((self.original_id, self.disputed_id))


class Login(Input):
    username: Text
    password: Text = Field(repr=False)


class Verification(Input):
    pair: Pair


class Consent(Verification):
    attention_id: Text


class Confirmation(Input):
    attention_id: Text
    claim_id: Text


class Introspection(Input):
    attention_id: Text | None = None
    pair: Pair | None = None


class Operation(Input):
    attention_id: Text
    tool: Text
    pair: Pair | None = None
    claim_id: Text | None = None


class Decision(Operation):
    action: Literal["list", "call"]
    application: Literal["host", "inspector"] = "host"


class Exchange(Operation):
    audience: Text
    scope: Text


class Registration(Verification):
    verification_id: Text | None = None
    summary: Text | None = None


@dataclass(frozen=True)
class Assignment:
    advisor: str
    attention: str
    customer: str
    card: str


ASSIGNMENTS = {
    "A01": Assignment("A01", "ATT-01", "CUS-0001", "CARD-0001"),
    "A02": Assignment("A02", "ATT-02", "CUS-0002", "CARD-0002"),
}
