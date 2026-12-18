"""Tests del cálculo local de cuotas (sin puertos, sin async)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from mcp_server.application.installment import calculate_installment
from mcp_server.domain.errors import InvalidInstallmentPlanError


def test_calculate_installment_french_system_known_value():
    cuota = calculate_installment(Decimal(1000), Decimal("0.02"), 12)

    assert cuota == Decimal("94.56")


def test_calculate_installment_zero_rate_divides_evenly():
    cuota = calculate_installment(Decimal(1000), Decimal(0), 4)

    assert cuota == Decimal("250.00")


def test_calculate_installment_rejects_non_positive_capital():
    with pytest.raises(InvalidInstallmentPlanError):
        calculate_installment(Decimal(0), Decimal("0.02"), 12)


def test_calculate_installment_rejects_negative_rate():
    with pytest.raises(InvalidInstallmentPlanError):
        calculate_installment(Decimal(1000), Decimal("-0.01"), 12)


def test_calculate_installment_rejects_non_positive_term():
    with pytest.raises(InvalidInstallmentPlanError):
        calculate_installment(Decimal(1000), Decimal("0.02"), 0)
