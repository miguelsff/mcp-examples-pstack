import pytest
from pydantic import ValidationError

from mcp_gateway.shared.security import Confirmation


@pytest.mark.parametrize(("field", "value"), [
    ("scope", "transactions:reverse tools:list"),
    ("scope", "Transactions:Reverse"),
    ("currency", "pen"),
    ("amount", 899.0),
    ("amount", "0.00"),
    ("amount", "-899.00"),
    ("amount", "899.0"),
    ("approval_ref", " "),
    ("transaction_id", ""),
])
def test_signed_confirmation_binding(field, value):
    data = {
        "purpose": "confirmation", "scope": "transactions:reverse",
        "amount": "899.00", "currency": "PEN", "approval_ref": "ok",
        "attention_id": "ATT-01", "transaction_id": "MOV-1007", "claim_id": "REC-0001",
        "role": "advisor", "sub": "A01", "sid": "S1", "jti": "J1", "iat": 20, "exp": 80,
    }
    assert Confirmation.model_validate(data).amount == "899.00"
    with pytest.raises(ValidationError):
        Confirmation.model_validate({**data, field: value})
