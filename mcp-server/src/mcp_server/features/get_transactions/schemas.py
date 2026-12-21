from datetime import date

from pydantic import field_validator, model_validator
from pydantic.experimental.missing_sentinel import MISSING

from mcp_server.shared.models.transaction import Model, Transaction


class Dates(Model):
    date_from: date | MISSING = MISSING
    date_to: date | MISSING = MISSING

    @field_validator("date_from", "date_to", mode="before")
    @classmethod
    def require_date(cls, value):
        if not isinstance(value, str) or len(value) != 10 or value[4] != "-" or value[7] != "-":
            raise ValueError("Se requiere una fecha AAAA-MM-DD")
        return value

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.date_from is not MISSING and self.date_to is not MISSING:
            if self.date_from > self.date_to:
                raise ValueError("Fechas invertidas")
        return self


class Transactions(Model):
    transactions: list[Transaction]
