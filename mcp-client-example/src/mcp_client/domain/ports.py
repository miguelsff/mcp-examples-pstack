"""Puerto que define las tools de banca que el cliente MCP necesita consumir."""

from __future__ import annotations

from typing import Protocol

from mcp_client.domain.dto import AccountDTO, BalanceDTO, CardDTO, MovementDTO


class BankingToolsPort(Protocol):
    """Contrato de acceso a las tools MCP de cuentas, tarjetas y resúmenes."""

    async def list_tool_names(self) -> set[str]: ...

    async def get_customer_accounts(self, customer_id: str) -> list[AccountDTO]: ...

    async def get_account_balance(self, account_id: str) -> BalanceDTO: ...

    async def get_account_transactions(
        self,
        account_id: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[MovementDTO]: ...

    async def get_customer_cards(self, customer_id: str) -> list[CardDTO]: ...

    async def get_card_status(self, card_id: str) -> str: ...

    async def calculate_installment(
        self, capital: str, tasa: str, plazo: int
    ) -> str: ...

    async def summarize_transactions(self, movements: list[MovementDTO]) -> str: ...
