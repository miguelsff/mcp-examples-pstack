"""Tests de los casos de uso de application/banking.py usando un fake del puerto."""

from __future__ import annotations

from dataclasses import dataclass, field

from mcp_client.application.banking import (
    build_installment_quote,
    get_account_overview,
    get_card_overview,
    summarize_account_movements,
)
from mcp_client.domain.dto import AccountDTO, BalanceDTO, CardDTO, MovementDTO


@dataclass
class FakeBankingToolsPort:
    accounts_by_customer: dict[str, list[AccountDTO]] = field(default_factory=dict)
    balances_by_account: dict[str, BalanceDTO] = field(default_factory=dict)
    movements_by_account: dict[str, list[MovementDTO]] = field(default_factory=dict)
    cards_by_customer: dict[str, list[CardDTO]] = field(default_factory=dict)
    status_by_card: dict[str, str] = field(default_factory=dict)

    async def list_tool_names(self) -> set[str]:
        return set()

    async def get_customer_accounts(self, customer_id: str) -> list[AccountDTO]:
        return self.accounts_by_customer.get(customer_id, [])

    async def get_account_balance(self, account_id: str) -> BalanceDTO:
        return self.balances_by_account[account_id]

    async def get_account_transactions(
        self,
        account_id: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[MovementDTO]:
        return self.movements_by_account.get(account_id, [])

    async def get_customer_cards(self, customer_id: str) -> list[CardDTO]:
        return self.cards_by_customer.get(customer_id, [])

    async def get_card_status(self, card_id: str) -> str:
        return self.status_by_card[card_id]

    async def calculate_installment(self, capital: str, tasa: str, plazo: int) -> str:
        return "94.56"

    async def summarize_transactions(self, movements: list[MovementDTO]) -> str:
        return f"resumen de {len(movements)} movimiento(s)"


def _account(account_id: str) -> AccountDTO:
    return AccountDTO(
        id=account_id,
        type="ahorros",
        currency="PEN",
        balance=BalanceDTO(available="100.00", current="100.00", currency="PEN"),
    )


def _movement(movement_id: str) -> MovementDTO:
    return MovementDTO(
        id=movement_id,
        date="2026-01-01T00:00:00",
        description="compra",
        amount="10.00",
        type="debito",
    )


def _card(card_id: str) -> CardDTO:
    return CardDTO(
        id=card_id,
        type="debito",
        last_four_digits="1234",
        status="activa",
        currency="PEN",
    )


async def test_get_account_overview_returns_balance_and_movements_of_first_account() -> (
    None
):
    port = FakeBankingToolsPort(
        accounts_by_customer={"CUST-0001": [_account("ACC-0001")]},
        balances_by_account={
            "ACC-0001": BalanceDTO(available="50.00", current="50.00", currency="PEN")
        },
        movements_by_account={"ACC-0001": [_movement("MOV-0001")]},
    )

    overview = await get_account_overview(port, "CUST-0001")

    assert overview.accounts == [_account("ACC-0001")]
    assert overview.primary_balance is not None
    assert overview.primary_balance.available == "50.00"
    assert overview.recent_movements == [_movement("MOV-0001")]


async def test_get_account_overview_handles_customer_without_accounts() -> None:
    port = FakeBankingToolsPort()

    overview = await get_account_overview(port, "CUST-9999")

    assert overview.accounts == []
    assert overview.primary_balance is None
    assert overview.recent_movements == []


async def test_get_card_overview_returns_status_of_first_card() -> None:
    port = FakeBankingToolsPort(
        cards_by_customer={"CUST-0001": [_card("CARD-0001")]},
        status_by_card={"CARD-0001": "activa"},
    )

    overview = await get_card_overview(port, "CUST-0001")

    assert overview.cards == [_card("CARD-0001")]
    assert overview.primary_status == "activa"


async def test_get_card_overview_handles_customer_without_cards() -> None:
    port = FakeBankingToolsPort()

    overview = await get_card_overview(port, "CUST-9999")

    assert overview.cards == []
    assert overview.primary_status is None


async def test_build_installment_quote_delegates_to_port() -> None:
    port = FakeBankingToolsPort()

    quote = await build_installment_quote(port, "1000", "0.02", 12)

    assert quote == "94.56"


async def test_summarize_account_movements_delegates_to_port() -> None:
    port = FakeBankingToolsPort()

    summary = await summarize_account_movements(port, [_movement("MOV-0001")])

    assert summary == "resumen de 1 movimiento(s)"
