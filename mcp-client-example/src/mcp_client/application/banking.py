"""Casos de uso de banca: orquestan llamadas a BankingToolsPort para la demo."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from mcp_client.domain.dto import AccountDTO, BalanceDTO, CardDTO, MovementDTO
from mcp_client.domain.ports import BankingToolsPort


@dataclass
class AccountOverview:
    accounts: list[AccountDTO]
    primary_balance: BalanceDTO | None
    recent_movements: list[MovementDTO]


@dataclass
class CardOverview:
    cards: list[CardDTO]
    primary_status: str | None


async def get_account_overview(
    port: BankingToolsPort, customer_id: str
) -> AccountOverview:
    """Cuentas de un cliente y, para la primera, su saldo y movimientos."""
    accounts = await port.get_customer_accounts(customer_id)
    if not accounts:
        return AccountOverview(accounts=[], primary_balance=None, recent_movements=[])

    primary_account_id = accounts[0].id
    primary_balance, recent_movements = await asyncio.gather(
        port.get_account_balance(primary_account_id),
        port.get_account_transactions(primary_account_id),
    )
    return AccountOverview(
        accounts=accounts,
        primary_balance=primary_balance,
        recent_movements=recent_movements,
    )


async def get_card_overview(port: BankingToolsPort, customer_id: str) -> CardOverview:
    """Tarjetas de un cliente y el estado de la primera."""
    cards = await port.get_customer_cards(customer_id)
    if not cards:
        return CardOverview(cards=[], primary_status=None)

    primary_status = await port.get_card_status(cards[0].id)
    return CardOverview(cards=cards, primary_status=primary_status)


async def build_installment_quote(
    port: BankingToolsPort, capital: str, tasa: str, plazo: int
) -> str:
    """Cuota fija (sistema francés) para un capital, tasa por periodo y plazo dados."""
    return await port.calculate_installment(capital, tasa, plazo)


async def summarize_account_movements(
    port: BankingToolsPort, movements: list[MovementDTO]
) -> str:
    """Resumen en lenguaje natural de una lista de movimientos ya obtenida."""
    return await port.summarize_transactions(movements)
