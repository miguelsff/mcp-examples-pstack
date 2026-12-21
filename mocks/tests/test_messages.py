def test_only_bank_context_can_be_sent(client, claim, calls):
    def grant(scope):
        return client.exchange("notify_customer", scope, claim_id=claim)

    lookup = grant("messages:read")
    send = grant("messages:send")
    read = grant("bank:claims:read")
    path = "/messages/notifications"
    query = {"claim_id": claim, "request_id": "aviso-1"}
    context_path = f"/bank/claims/{claim}/notification-context"
    pending = client.call(context_path, token=read, get=True)
    assert pending["template"] == "awaiting_confirmation" and not pending["template_data"]
    confirmation = client.confirmation(claim)["access_token"]
    write = client.exchange("reverse_transaction", "bank:reverse", token=confirmation, claim_id=claim)
    receipt = client.call(f"/bank/claims/{claim}/reversal", token=write)
    client.call(path, {"claim_id": claim}, token=lookup, status=404, get=True)
    client.call(path, {**query, **pending}, token=send, status=403)
    context = client.call(context_path, token=read, get=True)
    assert context["template"] == "reversed" and context["template_data"] == receipt
    body = {**query, **context}
    for field, value in (("claim_id", "REC-9999"), ("recipient_ref", "otro"),
                         ("template", "otro"), ("template_data", {})):
        client.call(path, {**body, field: value}, token=send, status=403)
    result = client.call(path, body, token=send)
    assert result == calls["notify_customer"][0]["output"]
    assert client.call(path, body, token=send) == result
    assert client.call(path, query, token=lookup, get=True) == result
    client.call(path, {**query, "request_id": "aviso-2"}, token=lookup, get=True, status=404)
    client.call(path, query, token=send, get=True, status=403)
    client.call(path, body, token=lookup, status=403)
