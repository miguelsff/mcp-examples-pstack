import pytest
from pydantic import ValidationError

from mcp_server.shared.models.transaction import Transaction


@pytest.mark.parametrize("field,value", [
    ("posted_at", "2025-01-01T00:00:00"),
    ("posted_at", "0"),
    ("amount", 899),
    ("amount", "-899.00\n"),
    ("amount", "-0899.00"),
    ("currency", "pen"),
    ("card_number", "extra"),
])
def test_invalid_transaction(field, value):
    movement = {
        "transaction_id": "1", "card_id": "a", "merchant_id": "b", "merchant_name": "C",
        "amount": "-899.00", "currency": "PEN", "status": "posted",
        "posted_at": "2025-10-11T18:25:00-05:00",
    }
    with pytest.raises(ValidationError):
        Transaction.model_validate(movement | {field: value})
