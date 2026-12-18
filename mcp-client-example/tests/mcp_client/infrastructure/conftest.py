"""Fixture: servidor MCP fake in-process con tools de prueba (sin red, sin mcp-server-example)."""

from __future__ import annotations

from copy import deepcopy

import pytest
from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel


class _BalanceDTO(BaseModel):
    available: str
    current: str
    currency: str


class _AccountDTO(BaseModel):
    id: str
    type: str
    currency: str
    alias: str | None = None
    balance: _BalanceDTO


class _MovementDTO(BaseModel):
    id: str
    date: str
    description: str
    amount: str
    type: str
    balance_after: str | None = None


class _CardDTO(BaseModel):
    id: str
    type: str
    last_four_digits: str
    status: str
    currency: str
    credit_limit: str | None = None
    available_credit: str | None = None


_ACCOUNTS: dict[str, list[_AccountDTO]] = {
    "CUST-0001": [
        _AccountDTO(
            id="ACC-0001",
            type="ahorros",
            currency="PEN",
            balance=_BalanceDTO(available="100.00", current="100.00", currency="PEN"),
        )
    ]
}
_BALANCES: dict[str, _BalanceDTO] = {
    "ACC-0001": _BalanceDTO(available="100.00", current="100.00", currency="PEN")
}
_MOVEMENTS: dict[str, list[_MovementDTO]] = {
    "ACC-0001": [
        _MovementDTO(
            id="MOV-0001",
            date="2026-01-01T00:00:00",
            description="compra",
            amount="10.00",
            type="debito",
        )
    ]
}
_CARDS: dict[str, list[_CardDTO]] = {
    "CUST-0001": [
        _CardDTO(
            id="CARD-0001",
            type="debito",
            last_four_digits="1234",
            status="activa",
            currency="PEN",
        )
    ]
}
_CARD_STATUS: dict[str, str] = {"CARD-0001": "activa"}


@pytest.fixture
def fake_server() -> MCPServer:
    """Servidor MCP con las mismas tools (nombres y formas) que mcp-server-example."""
    accounts = deepcopy(_ACCOUNTS)
    balances = deepcopy(_BALANCES)
    movements = deepcopy(_MOVEMENTS)
    cards = deepcopy(_CARDS)
    card_status = deepcopy(_CARD_STATUS)
    server: MCPServer = MCPServer("test-mcp-client")

    @server.tool(name="get_customer_accounts", description="test")
    async def _get_customer_accounts(customer_id: str) -> list[_AccountDTO]:
        if customer_id not in accounts:
            raise ValueError(f"Cliente '{customer_id}' no encontrado")
        return accounts[customer_id]

    @server.tool(name="get_account_balance", description="test")
    async def _get_account_balance(account_id: str) -> _BalanceDTO:
        if account_id not in balances:
            raise ValueError(f"Cuenta '{account_id}' no encontrada")
        return balances[account_id]

    @server.tool(name="get_account_transactions", description="test")
    async def _get_account_transactions(
        account_id: str,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[_MovementDTO]:
        return movements.get(account_id, [])

    @server.tool(name="get_customer_cards", description="test")
    async def _get_customer_cards(customer_id: str) -> list[_CardDTO]:
        return cards.get(customer_id, [])

    @server.tool(name="get_card_status", description="test")
    async def _get_card_status(card_id: str) -> str:
        if card_id not in card_status:
            raise ValueError(f"Tarjeta '{card_id}' no encontrada")
        return card_status[card_id]

    @server.tool(name="calculate_installment", description="test")
    def _calculate_installment(capital: str, tasa: str, plazo: int) -> str:
        return "94.56"

    @server.tool(name="summarize_transactions", description="test")
    async def _summarize_transactions(movements: list[_MovementDTO]) -> str:
        return f"resumen de {len(movements)} movimiento(s)"

    return server
