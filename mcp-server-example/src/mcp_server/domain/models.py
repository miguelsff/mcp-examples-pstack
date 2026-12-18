"""Entidades de dominio: cuenta, saldo, movimiento y tarjeta.

Modelos puros (sin dependencias de frameworks) para mantener el dominio
desacoplado de las capas de aplicación e infraestructura.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum


class AccountType(str, Enum):
    SAVINGS = "ahorros"
    CHECKING = "corriente"


class CardType(str, Enum):
    CREDIT = "credito"
    DEBIT = "debito"


class CardStatus(str, Enum):
    ACTIVE = "activa"
    BLOCKED = "bloqueada"
    EXPIRED = "vencida"


class MovementType(str, Enum):
    DEBIT = "debito"
    CREDIT = "credito"


@dataclass(frozen=True, slots=True)
class Balance:
    """Saldo de una cuenta en un momento dado."""

    available: Decimal
    current: Decimal
    currency: str

    def __post_init__(self) -> None:
        if len(self.currency) != 3:
            raise ValueError("currency debe ser un código ISO 4217 de 3 letras")
        if not self.available.is_finite() or not self.current.is_finite():
            raise ValueError("los montos de saldo deben ser finitos")
        if self.available < 0 or self.current < 0:
            raise ValueError("los montos de saldo no pueden ser negativos")


@dataclass(frozen=True, slots=True)
class Movement:
    """Movimiento (transacción) registrado sobre una cuenta o tarjeta."""

    id: str
    date: datetime
    description: str
    amount: Decimal
    type: MovementType
    balance_after: Decimal | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("id es requerido")
        if not self.amount.is_finite() or (
            self.balance_after is not None and not self.balance_after.is_finite()
        ):
            raise ValueError("los montos del movimiento deben ser finitos")
        if self.amount == 0:
            raise ValueError("amount no puede ser cero")


@dataclass(frozen=True, slots=True)
class Account:
    """Cuenta bancaria del cliente."""

    id: str
    type: AccountType
    currency: str
    balance: Balance
    alias: str | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("id es requerido")


@dataclass(frozen=True, slots=True)
class Card:
    """Tarjeta de crédito o débito del cliente."""

    id: str
    type: CardType
    last_four_digits: str
    status: CardStatus
    currency: str = "PEN"
    credit_limit: Decimal | None = None
    available_credit: Decimal | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("id es requerido")
        if len(self.last_four_digits) != 4 or not self.last_four_digits.isdigit():
            raise ValueError("last_four_digits debe tener 4 dígitos")
        if self.type is CardType.CREDIT and self.credit_limit is None:
            raise ValueError("las tarjetas de crédito requieren credit_limit")
        for amount in (self.credit_limit, self.available_credit):
            if amount is not None and not amount.is_finite():
                raise ValueError("los montos de tarjeta deben ser finitos")
