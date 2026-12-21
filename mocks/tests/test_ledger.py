import pytest

from bank import Ledger
from cas.models import ASSIGNMENTS, Pair, Registration


@pytest.mark.parametrize("client,indices", [("A", [0]), ("B", [1, 2])], indirect=["client"])
def test_payment_examples(client, calls, indices):
    read = client.exchange("get_transactions", "bank:read")
    sample = calls["get_transactions"][indices[0]]
    assert client.call("/bank/transactions", sample["input"], get=True, token=read) == sample["output"]
    for index in indices:
        verify = calls["verify_payment"][index]
        payment = client.exchange("verify_payment", "payments:verify", **verify["input"])
        assert client.call("/payments/verify", verify["input"], token=payment) == verify["output"]


def test_registration_reuses_the_number_for_the_same_pair(client, calls, pair):
    sample, = calls["create_claim"]
    assert client.register(**sample["input"]) == sample["output"]
    inverted = {"original_id": pair["disputed_id"], "disputed_id": pair["original_id"]}
    assert client.register(inverted) == sample["output"]


def test_first_registration_uses_processor_order_even_when_submitted_inverted(pair):
    bank = Ledger()
    customer = ASSIGNMENTS["cliente-a"]
    inverted = Pair(original_id=pair["disputed_id"], disputed_id=pair["original_id"])
    result = bank.register(customer, Registration(pair=inverted))
    assert bank.claim(customer, result["claim_id"]).pair == Pair(**pair)


def test_only_assigned_resources_with_strict_inputs(client, pair, calls):
    read = client.exchange("get_transactions", "bank:read")
    assert client.call("/bank/transactions", {"date_to": "2025-10-10"}, token=read, get=True) == {
        "transactions": []
    }
    for params in (
        {"date_from": "2025-10-12", "date_to": "2025-10-11"}, {"card_id": "CARD-0002"},
        {"date_from": "0"}, {"date_from": "20251011"},
        [("date_to", "2025-10-11"), ("date_to", "2025-10-12")],
    ):
        client.call("/bank/transactions", params, token=read, get=True, status=422)
    bad = {**pair, "disputed_id": pair["original_id"]}
    client.exchange("verify_payment", "payments:verify", pair=bad, status=422)
    payment = client.exchange("verify_payment", "payments:verify", pair=pair)
    client.call("/payments/verify", calls["verify_payment"][1]["input"], token=payment, status=403)
    client.call("/payments/verify", {"pair": pair, "amount": 899}, token=payment, status=422)
    client.call("/bank/transactions", token=payment, get=True, status=401)


def test_payment_outage_blocks_registration(client, pair, monkeypatch):
    def unavailable(_):
        raise TimeoutError

    payment = client.exchange("verify_payment", "payments:verify", pair=pair)
    with monkeypatch.context() as offline:
        offline.setattr("payments.lookup", unavailable)
        failure = client.call("/payments/verify", {"pair": pair}, token=payment, status=503)
        assert failure == {"code": "upstream_unavailable"}
        grant = client.exchange("create_claim", "bank:claims:create", pair=pair, ref=client.consent(pair))
        client.call("/bank/claims", {"pair": pair}, token=grant, status=503)
    assert client.register(pair) == {"claim_id": "REC-0001", "status": "awaiting_confirmation"}
