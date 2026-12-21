from datetime import datetime, timedelta, timezone

import pytest

from mcp_server.features.detect_duplicates.rules import find_duplicates
from mcp_server.shared.models.transaction import Transaction


@pytest.fixture
def charge():
    return Transaction(
        transaction_id="1", card_id="a", merchant_id="b", merchant_name="Comercio",
        amount="-899.00", currency="PEN", status="posted",
        posted_at=datetime(2025, 10, 11, 18, 25, tzinfo=timezone(timedelta(hours=-5))),
    )


@pytest.mark.parametrize("seconds,expected", [(8, True), (60, True), (60.01, False), (61, False)])
def test_inclusive_window(charge, seconds, expected):
    later = charge.model_copy(update={
        "transaction_id": "2",
        "posted_at": charge.posted_at.astimezone(timezone.utc) + timedelta(seconds=seconds),
    })
    candidates = find_duplicates([later, charge], 60)
    assert len(candidates) == int(expected)
    if expected:
        assert candidates[0].seconds_apart == seconds
        assert candidates[0].pair.model_dump() == {"original_id": "1", "disputed_id": "2"}


@pytest.mark.parametrize("change", [
    {"card_id": "c"}, {"merchant_id": "d"}, {"currency": "USD"}, {"amount": "-899.01"},
    {"amount": "899.00"}, {"status": "pending"}, {"transaction_id": "1"},
])
def test_exclusions(charge, change):
    other = charge.model_copy(update={"transaction_id": "2"} | change)
    assert not find_duplicates([charge, other], 60)


def test_all_pairs_in_window(charge):
    charges = [charge.model_copy(update={
        "transaction_id": str(s), "posted_at": charge.posted_at + timedelta(seconds=s),
    }) for s in (1, 10, 65)]
    pairs = [c.pair for c in find_duplicates(charges, 60)]
    assert [(pair.original_id, pair.disputed_id) for pair in pairs] == [("1", "10"), ("10", "65")]
