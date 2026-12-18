"""Fixtures y fakes compartidos para los tests de la capa application."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

import pytest
from mcp_server.domain.errors import (
    AccountNotFoundError,
    CardNotFoundError,
    NotFoundError,
)
from mcp_server.domain.models import (
    Account,
    AccountType,
    Balance,
    Card,
    CardStatus,
    CardType,
    Movement,
    MovementType,
)


@dataclass
class FakeAccountsApi:
    """Implementación en memoria de AccountsApiPort."""

    accounts_by_customer: dict[str, list[str]] = field(default_factory=dict)
    accounts: dict[str, Account] = field(default_factory=dict)
    movements: dict[str, list[Movement]] = field(default_factory=dict)

    async def get_accounts(self, customer_id: str) -> list[Account]:
        account_ids = self.accounts_by_customer.get(customer_id)
        if account_ids is None:
            raise NotFoundError(f"No se encontró el cliente '{customer_id}'")
        return [self.accounts[account_id] for account_id in account_ids]

    async def get_balance(self, account_id: str) -> Balance:
        account = self.accounts.get(account_id)
        if account is None:
            raise AccountNotFoundError(account_id)
        return account.balance

    async def get_movements(
        self,
        account_id: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[Movement]:
        if account_id not in self.accounts:
            raise AccountNotFoundError(account_id)
        return self.movements.get(account_id, [])


@dataclass
class FakeCardsApi:
    """Implementación en memoria de CardsApiPort."""

    cards_by_customer: dict[str, list[str]] = field(default_factory=dict)
    cards: dict[str, Card] = field(default_factory=dict)
    movements: dict[str, list[Movement]] = field(default_factory=dict)

    async def get_cards(self, customer_id: str) -> list[Card]:
        card_ids = self.cards_by_customer.get(customer_id)
        if card_ids is None:
            raise NotFoundError(f"No se encontró el cliente '{customer_id}'")
        return [self.cards[card_id] for card_id in card_ids]

    async def get_card(self, card_id: str) -> Card:
        card = self.cards.get(card_id)
        if card is None:
            raise CardNotFoundError(card_id)
        return card

    async def get_movements(
        self,
        card_id: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[Movement]:
        if card_id not in self.cards:
            raise CardNotFoundError(card_id)
        return self.movements.get(card_id, [])


@dataclass
class FakeSummaryGenerator:
    """Implementación en memoria de SummaryGeneratorPort que registra sus llamadas."""

    response: str = "Resumen generado por el LLM."
    calls: list[list[Movement]] = field(default_factory=list)

    async def summarize(self, movements: list[Movement]) -> str:
        self.calls.append(movements)
        return self.response


@pytest.fixture
def account() -> Account:
    return Account(
        id="ACC-0001",
        type=AccountType.SAVINGS,
        currency="PEN",
        balance=Balance(
            available=Decimal("6433.70"), current=Decimal("6433.70"), currency="PEN"
        ),
        alias="Cuenta Sueldo",
    )


@pytest.fixture
def account_movements() -> list[Movement]:
    return [
        Movement(
            id="MOV-0001",
            date=datetime(2025, 10, 1, 9, 15),
            description="Depósito en ventanilla",
            amount=Decimal("1500.00"),
            type=MovementType.CREDIT,
            balance_after=Decimal("6500.00"),
        ),
        Movement(
            id="MOV-0002",
            date=datetime(2025, 10, 3, 14, 22),
            description="Pago de servicio de luz",
            amount=Decimal("-120.50"),
            type=MovementType.DEBIT,
            balance_after=Decimal("6379.50"),
        ),
    ]


@pytest.fixture
def accounts_api(
    account: Account, account_movements: list[Movement]
) -> FakeAccountsApi:
    return FakeAccountsApi(
        accounts_by_customer={"CUST-0001": [account.id]},
        accounts={account.id: account},
        movements={account.id: account_movements},
    )


@pytest.fixture
def credit_card() -> Card:
    return Card(
        id="CARD-0001",
        type=CardType.CREDIT,
        last_four_digits="4521",
        status=CardStatus.ACTIVE,
        currency="PEN",
        credit_limit=Decimal("5000.00"),
        available_credit=Decimal("4315.60"),
    )


@pytest.fixture
def blocked_card() -> Card:
    return Card(
        id="CARD-0003",
        type=CardType.CREDIT,
        last_four_digits="3012",
        status=CardStatus.BLOCKED,
        currency="PEN",
        credit_limit=Decimal("2500.00"),
        available_credit=Decimal("2500.00"),
    )


@pytest.fixture
def cards_api(credit_card: Card, blocked_card: Card) -> FakeCardsApi:
    return FakeCardsApi(
        cards_by_customer={"CUST-0001": [credit_card.id]},
        cards={credit_card.id: credit_card, blocked_card.id: blocked_card},
    )


@pytest.fixture
def summary_generator() -> FakeSummaryGenerator:
    return FakeSummaryGenerator()
