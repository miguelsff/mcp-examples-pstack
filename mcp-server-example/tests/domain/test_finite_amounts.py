from datetime import datetime
from decimal import Decimal

import pytest
from mcp_server.application.installment import calculate_installment
from mcp_server.domain.errors import InvalidInstallmentPlanError
from mcp_server.domain.models import (
    Balance,
    Card,
    CardStatus,
    CardType,
    Movement,
    MovementType,
)


@pytest.mark.parametrize("invalid", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_domain_rejects_nonfinite_money(invalid):
    value = Decimal(invalid)
    with pytest.raises(ValueError):
        Balance(value, Decimal(0), "PEN")
    with pytest.raises(ValueError):
        Movement("MOV-1", datetime(2025, 1, 1), "dato", value, MovementType.CREDIT)
    with pytest.raises(ValueError):
        Movement(
            "MOV-1",
            datetime(2025, 1, 1),
            "dato",
            Decimal(1),
            MovementType.CREDIT,
            value,
        )
    with pytest.raises(ValueError):
        Card("CARD-1", CardType.CREDIT, "1234", CardStatus.ACTIVE, credit_limit=value)


@pytest.mark.parametrize("invalid", ["NaN", "sNaN", "Infinity", "-Infinity"])
@pytest.mark.parametrize("field", ["capital", "tasa"])
def test_installment_rejects_nonfinite_before_arithmetic(invalid, field):
    args = {"capital": Decimal(1000), "tasa": Decimal("0.02"), "plazo": 12}
    args[field] = Decimal(invalid)
    with pytest.raises(InvalidInstallmentPlanError):
        calculate_installment(**args)


@pytest.mark.parametrize("periods", [True, 1.5, "12", 0])
def test_installment_requires_positive_integer_periods(periods):
    with pytest.raises(InvalidInstallmentPlanError):
        calculate_installment(Decimal(1000), Decimal("0.02"), periods)
