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


@pytest.mark.parametrize("seconds,reason", [
    (8, "Diferencia de 8 segundos"),
    (59, "Diferencia de 59 segundos"),
    (60, "Diferencia de 60 segundos"),
    (60.01, None),
    (61, None),
])
def test_inclusive_window(charge, seconds, reason):
    later = charge.model_copy(update={
        "transaction_id": "2",
        "posted_at": charge.posted_at.astimezone(timezone.utc) + timedelta(seconds=seconds),
    })
    movements = [later, charge]
    candidates = find_duplicates(movements, 60)
    assert find_duplicates(movements, 60) == candidates
    assert len(candidates) == (0 if reason is None else 1)
    if reason is not None:
        assert candidates[0].reasons == ["Misma tarjeta, comercio, importe y moneda", reason]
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


@pytest.fixture
def later_charge(charge):
    return charge.model_copy(update={
        "transaction_id": "2", "posted_at": charge.posted_at + timedelta(seconds=8),
    })


def test_repeated_charge_does_not_duplicate_a_candidate(charge, later_charge):
    replay = charge.model_copy(update={"posted_at": charge.posted_at + timedelta(seconds=16)})
    candidates = find_duplicates([charge, charge, later_charge, replay], 60)
    assert [c.pair.model_dump() for c in candidates] == [{"original_id": "1", "disputed_id": "2"}]


@pytest.mark.parametrize("change", [{"amount": "899.00"}, {"amount": "0.00"}, {"status": "pending"}])
def test_only_posted_debits_can_match(charge, change):
    first = charge.model_copy(update=change)
    second = first.model_copy(update={"transaction_id": "2"})
    assert find_duplicates([first, second], 60) == []


def test_the_supplied_window_controls_detection(charge, later_charge):
    assert not find_duplicates([charge, later_charge], 7)
    assert len(find_duplicates([charge, later_charge], 8)) == 1


def test_repeated_id_still_allows_every_distinct_pair_in_a_later_window(charge):
    charges = [charge.model_copy(update={
        "transaction_id": name, "posted_at": charge.posted_at + timedelta(seconds=offset),
    }) for name, offset in (("A", 0), ("A", 61), ("B", 69), ("C", 77))]
    pairs = [candidate.pair for candidate in find_duplicates(charges, 60)]
    assert [(p.original_id, p.disputed_id) for p in pairs] == [("A", "B"), ("A", "C"), ("B", "C")]
