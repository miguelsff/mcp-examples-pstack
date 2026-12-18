"""Puertos (interfaces) del dominio hacia las APIs externas.

Protocolos que definen los contratos que debe cumplir la capa de
infraestructura (clientes HTTP, LLM, etc.) para que la capa de aplicación
pueda operar sin conocer detalles de implementación.
"""

from __future__ import annotations

from typing import Protocol

from .models import Account, Balance, Card, Movement


class AccountsApiPort(Protocol):
    """Contrato para consultar cuentas y sus movimientos."""

    async def get_accounts(self, customer_id: str) -> list[Account]:
        """Obtiene las cuentas del cliente."""
        ...

    async def get_balance(self, account_id: str) -> Balance:
        """Obtiene el saldo de una cuenta puntual."""
        ...

    async def get_movements(
        self,
        account_id: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[Movement]:
        """Obtiene los movimientos de una cuenta en un rango de fechas."""
        ...


class CardsApiPort(Protocol):
    """Contrato para consultar tarjetas y sus movimientos."""

    async def get_cards(self, customer_id: str) -> list[Card]:
        """Obtiene las tarjetas del cliente."""
        ...

    async def get_card(self, card_id: str) -> Card:
        """Obtiene el detalle de una tarjeta puntual."""
        ...

    async def get_movements(
        self,
        card_id: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[Movement]:
        """Obtiene los movimientos de una tarjeta en un rango de fechas."""
        ...


class SummaryGeneratorPort(Protocol):
    """Contrato para generar resúmenes en lenguaje natural a partir de movimientos."""

    async def summarize(self, movements: list[Movement]) -> str:
        """Genera un resumen en lenguaje natural de los movimientos dados."""
        ...
