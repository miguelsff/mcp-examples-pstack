from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest


@pytest.mark.parametrize("client,indices", [("A01", [0]), ("A02", [1, 2])], indirect=["client"])
def test_payment_and_claim_examples(client, calls, indices):
    read = client.exchange("get_transactions", "bank:read")
    sample = calls["get_transactions"][indices[0]]
    assert client.call("/bank/transactions", sample["input"], get=True, token=read) == sample["output"]
    for index in indices:
        verify = calls["verify_payment"][index]
        payment = client.exchange("verify_payment", "payments:verify", **verify["input"])
        assert client.call("/payments/verify", verify["input"], token=payment) == verify["output"]
        sample = calls["create_claim"][index]
        result = client.register(**sample["input"])
        assert result["status"] == sample["output"]["status"]
        assert client.register(**sample["input"]) == result
        if index:
            assert client.confirmation(result["claim_id"], 409)["code"] == "claim_not_reversible"


def test_pending_recheck_and_canonical_pair(client, pair):
    claim = client.register(pair, summary="Confirmado", verification_id="VER-0002")
    assert claim == {"claim_id": "REC-0001", "status": "pending_review"}
    client.confirmation(claim["claim_id"], 409)
    reverse = {"original_id": pair["disputed_id"], "disputed_id": pair["original_id"]}
    assert client.register(reverse, verification_id="VER-0001") == {
        "claim_id": claim["claim_id"], "status": "awaiting_confirmation"
    }


def test_simultaneous_approvals_and_recovery(client, calls, claim, pair):
    read = client.exchange("get_transactions", "bank:read")
    original = client.call("/bank/transactions", get=True, token=read)["transactions"]
    confirmations = [client.confirmation(claim)["access_token"] for _ in range(2)]
    tokens = [client.exchange("reverse_transaction", "bank:reverse", token=c, claim_id=claim)
              for c in confirmations]
    receipt_token = client.exchange("reverse_transaction", "bank:claims:read",
                                    token=confirmations[0], claim_id=claim)
    path = f"/bank/claims/{claim}/reversal"
    client.call(path, token=receipt_token, get=True, status=404)
    client.call(path, {"amount": "1.00"}, token=tokens[0], status=422)
    client.call(path, token=client.session, status=401)
    client.call(path, token=read, status=403)
    client.call(path.replace("0001", "0002"), token=tokens[0], status=403)
    barrier = Barrier(2)

    def send(token):
        barrier.wait(timeout=5)
        return client.call(path, token=token)

    expected = calls["reverse_transaction"][0]["output"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(send, tokens)) == [expected, expected]
    assert client.call(path, token=tokens[0], status=409)["code"] == "claim_not_reversible"
    client.exchange("reverse_transaction", "bank:reverse", token=confirmations[0],
                    claim_id=claim, status=409)
    receipt_token = client.exchange("reverse_transaction", "bank:claims:read",
                                    token=confirmations[0], claim_id=claim)
    assert client.call(path, token=receipt_token, get=True) == expected
    assert client.register(pair)["status"] == "reversed"
    client.confirmation(claim, 409)
    after = client.call("/bank/transactions", get=True, token=read)["transactions"]
    assert after[:-1] == original
    assert after[-1]["transaction_id"] == "EXT-0001" and after[-1]["amount"] == "899.00"
    client.call("/cas/logout", token=client.session, service="host")
    for token in tokens:
        client.call(path, token=token, status=401)
    client.call(path, token=receipt_token, status=401, get=True)
    new_read = client.exchange("get_transactions", "bank:read", token=client.login()["access_token"])
    assert client.call("/bank/transactions", get=True, token=new_read)["transactions"] == after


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


def test_payment_outage_blocks_new_credit(client, pair, monkeypatch):
    def unavailable(_):
        raise TimeoutError

    payment = client.exchange("verify_payment", "payments:verify", pair=pair)
    with monkeypatch.context() as offline:
        offline.setattr("payments.lookup", unavailable)
        failure = client.call("/payments/verify", {"pair": pair}, token=payment, status=503)
        assert failure == {"code": "upstream_unavailable"}
        pending = client.register(pair, verification_id="VER-0001")
        assert pending["status"] == "pending_review"
    claim = client.register(pair, verification_id="VER-0001")
    assert claim["claim_id"] == pending["claim_id"]
    confirmation = client.confirmation(claim["claim_id"])["access_token"]
    grant = client.exchange("reverse_transaction", "bank:reverse", token=confirmation,
                            claim_id=claim["claim_id"])
    monkeypatch.setattr("payments.lookup", unavailable)
    client.call("/bank/claims/REC-0001/reversal", token=grant, status=409)
    read = client.exchange("get_transactions", "bank:read")
    assert len(client.call("/bank/transactions", token=read, get=True)["transactions"]) == 2
