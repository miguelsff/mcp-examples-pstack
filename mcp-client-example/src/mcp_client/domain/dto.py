"""DTOs de transporte: representan el `structured_content` que expone mcp-server-example.

Mismos campos que `_dto.py` del server (Decimal/datetime como `str`) porque el servidor ya
serializa así; aquí solo se valida y tipa lo que llega por MCP.
"""

from __future__ import annotations

from pydantic import BaseModel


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


class CardDTO(BaseModel):
    id: str
    type: str
    last_four_digits: str
    status: str
    currency: str
    credit_limit: str | None = None
    available_credit: str | None = None
