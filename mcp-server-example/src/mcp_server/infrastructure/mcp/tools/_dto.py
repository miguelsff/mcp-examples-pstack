"""DTOs JSON: importes y fechas siguen siendo strings en las respuestas."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from mcp.types import ToolAnnotations
from mcp_server.application.accounts import parse_local_date
from mcp_server.domain.models import Account, Balance, Card, Movement, MovementType
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

MAX_SUMMARY_MOVEMENTS = 100
MAX_SUMMARY_DESCRIPTION = 500
MAX_SUMMARY_BYTES = 65_536


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("identificador vacío")
    return value


def _finite_money(value: str) -> str:
    try:
        if not Decimal(value).is_finite():
            raise ValueError("importe no finito")
    except InvalidOperation as exc:
        raise ValueError("importe decimal inválido") from exc
    return value


def _local_date(value: str) -> str:
    parse_local_date(value)
    return value


def _movement_date(value: str) -> str:
    datetime.fromisoformat(value)
    return value


def _nonzero_money(value: str) -> str:
    _finite_money(value)
    if Decimal(value) == 0:
        raise ValueError("amount no puede ser cero")
    return value


Identifier = Annotated[str, Field(min_length=1), AfterValidator(_not_blank)]
MoneyInput = Annotated[str, AfterValidator(_finite_money)]
LocalDateInput = Annotated[str, AfterValidator(_local_date)]


def read_annotations(*, open_world: bool = True) -> ToolAnnotations:
    return ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=open_world,
    )


class BalanceDTO(BaseModel):
    available: str
    current: str
    currency: str


class AccountDTO(BaseModel):
    id: str
    type: str
    currency: str
    alias: str | None = None
    balance: BalanceDTO


class MovementDTO(BaseModel):
    id: str
    date: str
    description: str
    amount: str
    type: str
    balance_after: str | None = None


class SummaryMovementDTO(MovementDTO):
    """Restricciones de entrada del resumen; no restringen salidas de consultas."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    id: Identifier
    date: Annotated[str, AfterValidator(_movement_date)]
    description: str = Field(max_length=MAX_SUMMARY_DESCRIPTION)
    amount: Annotated[str, AfterValidator(_nonzero_money)]
    type: Literal["debito", "credito"]
    balance_after: MoneyInput | None = None


class CardDTO(BaseModel):
    id: str
    type: str
    last_four_digits: str
    status: str
    currency: str
    credit_limit: str | None = None
    available_credit: str | None = None


def balance_to_dto(balance: Balance) -> BalanceDTO:
    return BalanceDTO(
        available=str(balance.available),
        current=str(balance.current),
        currency=balance.currency,
    )


def account_to_dto(account: Account) -> AccountDTO:
    return AccountDTO(
        id=account.id,
        type=account.type.value,
        currency=account.currency,
        alias=account.alias,
        balance=balance_to_dto(account.balance),
    )


def movement_to_dto(movement: Movement) -> MovementDTO:
    return MovementDTO(
        id=movement.id,
        date=movement.date.isoformat(),
        description=movement.description,
        amount=str(movement.amount),
        type=movement.type.value,
        balance_after=str(movement.balance_after)
        if movement.balance_after is not None
        else None,
    )


def movement_dto_to_domain(dto: MovementDTO) -> Movement:
    return Movement(
        id=dto.id,
        date=datetime.fromisoformat(dto.date),
        description=dto.description,
        amount=Decimal(dto.amount),
        type=MovementType(dto.type),
        balance_after=Decimal(dto.balance_after)
        if dto.balance_after is not None
        else None,
    )


def card_to_dto(card: Card) -> CardDTO:
    return CardDTO(
        id=card.id,
        type=card.type.value,
        last_four_digits=card.last_four_digits,
        status=card.status.value,
        currency=card.currency,
        credit_limit=str(card.credit_limit) if card.credit_limit is not None else None,
        available_credit=str(card.available_credit)
        if card.available_credit is not None
        else None,
    )
