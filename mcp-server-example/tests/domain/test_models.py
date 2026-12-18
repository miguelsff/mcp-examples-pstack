"""Tests de las validaciones de __post_init__ en las entidades de dominio."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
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


class TestBalance:
    def test_valid_balance(self) -> None:
        balance = Balance(
            available=Decimal("100.00"), current=Decimal("100.00"), currency="PEN"
        )
        assert balance.currency == "PEN"

    def test_currency_must_have_three_letters(self) -> None:
        with pytest.raises(ValueError, match="currency"):
            Balance(available=Decimal(0), current=Decimal(0), currency="PE")

    def test_available_cannot_be_negative(self) -> None:
        with pytest.raises(ValueError, match="no pueden ser negativos"):
            Balance(available=Decimal(-1), current=Decimal(0), currency="PEN")

    def test_current_cannot_be_negative(self) -> None:
        with pytest.raises(ValueError, match="no pueden ser negativos"):
            Balance(available=Decimal(0), current=Decimal(-1), currency="PEN")


class TestMovement:
    def _make(self, **overrides: object) -> Movement:
        defaults: dict[str, object] = {
            "id": "MOV-0001",
            "date": datetime(2025, 10, 1),
            "description": "Movimiento",
            "amount": Decimal("10.00"),
            "type": MovementType.CREDIT,
        }
        defaults.update(overrides)
        return Movement(**defaults)  # type: ignore[arg-type]

    def test_valid_movement(self) -> None:
        movement = self._make()
        assert movement.amount == Decimal("10.00")

    def test_id_is_required(self) -> None:
        with pytest.raises(ValueError, match="id es requerido"):
            self._make(id="")

    def test_amount_cannot_be_zero(self) -> None:
        with pytest.raises(ValueError, match="amount no puede ser cero"):
            self._make(amount=Decimal(0))


class TestAccount:
    def _make_balance(self) -> Balance:
        return Balance(
            available=Decimal("100.00"), current=Decimal("100.00"), currency="PEN"
        )

    def test_valid_account(self) -> None:
        account = Account(
            id="ACC-0001",
            type=AccountType.SAVINGS,
            currency="PEN",
            balance=self._make_balance(),
        )
        assert account.id == "ACC-0001"

    def test_id_is_required(self) -> None:
        with pytest.raises(ValueError, match="id es requerido"):
            Account(
                id="",
                type=AccountType.SAVINGS,
                currency="PEN",
                balance=self._make_balance(),
            )


class TestCard:
    def test_valid_debit_card(self) -> None:
        card = Card(
            id="CARD-0001",
            type=CardType.DEBIT,
            last_four_digits="1234",
            status=CardStatus.ACTIVE,
        )
        assert card.last_four_digits == "1234"

    def test_id_is_required(self) -> None:
        with pytest.raises(ValueError, match="id es requerido"):
            Card(
                id="",
                type=CardType.DEBIT,
                last_four_digits="1234",
                status=CardStatus.ACTIVE,
            )

    @pytest.mark.parametrize("digits", ["123", "12345", "12ab"])
    def test_last_four_digits_must_be_four_numeric_chars(self, digits: str) -> None:
        with pytest.raises(ValueError, match="last_four_digits"):
            Card(
                id="CARD-0001",
                type=CardType.DEBIT,
                last_four_digits=digits,
                status=CardStatus.ACTIVE,
            )

    def test_credit_card_requires_credit_limit(self) -> None:
        with pytest.raises(ValueError, match="credit_limit"):
            Card(
                id="CARD-0001",
                type=CardType.CREDIT,
                last_four_digits="1234",
                status=CardStatus.ACTIVE,
                credit_limit=None,
            )

    def test_credit_card_with_credit_limit_is_valid(self) -> None:
        card = Card(
            id="CARD-0001",
            type=CardType.CREDIT,
            last_four_digits="1234",
            status=CardStatus.ACTIVE,
            credit_limit=Decimal("5000.00"),
        )
        assert card.credit_limit == Decimal("5000.00")
