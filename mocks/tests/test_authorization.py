import os
from secrets import token_urlsafe
from time import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key

from advisor import contracts
from main import create_app

ORIGIN = "http://127.0.0.1:8300"
AUDIENCE = "http://127.0.0.1:8100/tools"


def decode(token, key, audience=AUDIENCE):
    return jwt.decode(token, key.public_key(), algorithms=["RS256"], issuer=ORIGIN + "/cas",
                      audience=audience)


def test_startup_requires_distinct_credentials(configured, monkeypatch):
    monkeypatch.setenv("FRAUD_SERVER_MOCKS_TOKEN", os.environ["FRAUD_HOST_MOCKS_TOKEN"])
    with pytest.raises(RuntimeError):
        create_app()
    monkeypatch.delenv("FRAUD_SERVER_MOCKS_TOKEN")
    with pytest.raises(RuntimeError):
        create_app()


def test_login_and_invalid_inputs(client, key):
    bad = {"username": "asesor", "password": "incorrecta"}
    assert client.request("POST", "/cas/login", json=bad).status_code == 401
    client.call("/cas/login", bad, service="gateway", status=403)
    assert client.call("/cas/login", bad, service="host", status=401) == {"code": "invalid_credentials"}
    assert client.call("/cas/login", {**bad, "token": "privado"}, service="host", status=422) == {
        "code": "invalid_input"
    }
    login = client.login()
    assert login["attention_id"] == "ATT-01" and login["advisor_id"] == "A01"
    assert login["token_type"] == "Bearer" and 0 < login["expires_in"] <= 900
    claims = decode(login["access_token"], key)
    assert claims["role"] == "advisor" and claims["purpose"] == "session"
    assert claims["sub"] == "A01" and claims["sid"] != decode(client.session, key)["sid"]
    assert claims["exp"] - claims["iat"] <= 900
    assert set(claims["scope"].split()) == {
        "tools:list", "transactions:read", "payments:verify", "cases:summarize",
        "claims:create", "notifications:send",
    }
    assert client.call("/cas/introspect", token=login["access_token"]) == {
        "sub": "A01", "sid": claims["sid"], "active": True, "attention_id": "ATT-01"
    }


def test_context_only_trusts_the_server_and_the_bound_session(client, key, pair):
    body = {"attention_id": "ATT-01", "pair": pair}
    context = client.call("/cas/context", body, token=client.session)
    assert context == {
        "sub": "A01", "sid": decode(client.session, key)["sid"],
        "attention_id": "ATT-01", "products": ["CARD-0001"],
    }
    for service in ("host", "gateway"):
        client.call("/cas/context", body, service=service, token=client.session, status=403)
    client.call("/cas/context", body | {"sub": "A02"}, token=client.session, status=422)
    for change in ({"attention_id": "ATT-02"}, {"pair": pair | {"disputed_id": "MOV-2002"}}):
        assert client.call("/cas/context", body | change, token=client.session, status=403) == {
            "code": "forbidden"
        }


def test_token_validation(client, key):
    payload = decode(client.session, key)
    wrong_key = generate_private_key(65537, 2048)
    client.call("/cas/introspect", token=jwt.encode(payload, wrong_key, algorithm="RS256"), status=401)
    for field, value in (
        ("aud", ORIGIN + "/bank"), ("iss", ORIGIN), ("exp", int(time()) - 1), ("jti", ""),
        ("sid", "no-existe"), ("iat", int(time()) + 40), ("role", "customer"),
    ):
        token = jwt.encode({**payload, field: value}, key, algorithm="RS256")
        client.call("/cas/introspect", token=token, status=401)
    for field, value in (("attention_id", "ATT-02"), ("sub", "A02"), ("purpose", "confirmation")):
        token = jwt.encode({**payload, field: value}, key, algorithm="RS256")
        client.call("/cas/introspect", token=token, status=403)


def test_catalog_and_execution_policy(client, pair, claim):
    def allow(tool, action="list", token=client.session, attention="ATT-01", ref=None, **resource):
        return client.call("/opa/decision", {
            "action": action, "tool": tool, "attention_id": attention, **resource,
        }, token=token, service="gateway", ref=ref)["allow"]

    confirmation = client.confirmation(claim)["access_token"]
    permissions = contracts.http()["mcp"]["permissions"]
    for tool, rule in permissions.items():
        assert allow(tool) is (rule["purpose"] == "session")
        assert allow(tool, token=confirmation) is (rule["purpose"] == "confirmation")
        assert not allow(tool, attention="ATT-02")
    assert not allow("desconocida")
    assert not allow("reverse_transaction", "call", claim_id=claim)
    assert allow("reverse_transaction", "call", token=confirmation, claim_id=claim)
    assert not allow("reverse_transaction", "call", token=confirmation, claim_id="REC-0002")
    assert not allow("create_claim", "call", pair=pair)
    assert allow("create_claim", "call", pair=pair, ref=client.consent(pair))
    assert not allow("get_transactions", "call", ref=client.consent(pair))


def test_exchange_matches_matrix(client, claim, pair):
    proof = client.consent(pair)
    confirmation = client.confirmation(claim)["access_token"]
    permissions = contracts.http()["mcp"]["permissions"]
    scopes = {s for rule in permissions.values() for s in rule["delegatedScopes"]}
    for tool, rule in permissions.items():
        context = {"pair": pair, "claim_id": claim}
        args = {name: context[name] for name in rule.get("exchangeRequired", [])}
        if rule.get("proofHeader"):
            args["ref"] = proof
        if rule["purpose"] == "confirmation":
            args["token"] = confirmation
        for scope in scopes:
            client.exchange(tool, scope, status=200 if scope in rule["delegatedScopes"] else 403, **args)
    client.exchange("summarize_case", "bank:read", status=403)
    client.exchange("get_transactions", "bank:read", pair=pair, status=403)
    client.exchange("get_transactions", "bank:read", audience=ORIGIN + "/payments", status=403)
    client.exchange("reverse_transaction", "bank:reverse", claim_id=claim, status=403)
    client.exchange("reverse_transaction", "bank:reverse", token=confirmation, status=403)


def test_opa_reloads_access_for_the_same_authenticated_session(client, monkeypatch, tmp_path):
    path = tmp_path / "access.yaml"
    monkeypatch.setenv("OPA_POLICY_FILE", str(path))
    data = {"action": "call", "tool": "get_transactions", "attention_id": "ATT-01", "application": "host"}

    def allowed():
        return client.call("/opa/decision", data, token=client.session, service="gateway")["allow"]

    assert allowed() is False
    path.write_text(
        "tools:\n  get_transactions: {scope: 'transactions:read', roles: [advisor], "
        "applications: [host], environments: [test]}\n",
        encoding="utf-8",
    )
    assert allowed() is True
    data["application"] = "inspector"
    assert allowed() is False
    data["application"] = "host"
    path.write_text("tools: {}\n", encoding="utf-8")
    assert allowed() is False


def test_new_sessions_receive_current_grants_without_mutating_older_tokens(client, key, monkeypatch, tmp_path):
    path = tmp_path / "access.yaml"
    monkeypatch.setenv("OPA_POLICY_FILE", str(path))
    path.write_text(
        "tools:\n"
        "  add: {scope: 'math:add', roles: [advisor], applications: [host], environments: [test]}\n"
        "  multiply: {scope: 'math:multiply', roles: [other], applications: [host], environments: [test]}\n",
        encoding="utf-8",
    )
    fresh = client.login()["access_token"]
    assert set(decode(fresh, key)["scope"].split()) == {"tools:list", "math:add"}
    decision = {"action": "call", "tool": "add", "attention_id": "ATT-01"}
    assert client.call("/opa/decision", decision, token=fresh, service="gateway")["allow"] is True
    assert client.call("/opa/decision", decision, token=client.session, service="gateway")["allow"] is False
    assert client.call("/cas/introspect", token=client.session)["active"] is True


def test_consent_cannot_cross_sessions_or_attentions(client, pair, calls, monkeypatch):
    ref = client.consent(pair)
    data = {"attention_id": client.attention, "pair": pair}
    client.call("/cas/introspect", data, token=client.session, ref=ref)
    another = client.login()["access_token"]
    client.call("/cas/introspect", data, token=another, ref=ref, status=403)
    client.call("/cas/introspect", {"attention_id": "ATT-02"}, token=client.session, status=403)
    foreign = calls["verify_payment"][1]["input"]["pair"]
    client.call("/cas/consents", {**data, "pair": foreign}, token=client.session, service="host", status=403)
    client.exchange("verify_payment", "payments:verify", pair=foreign, status=403)
    client.exchange("create_claim", "bank:claims:create", pair=pair, ref=ref, token=another, status=403)
    for bad in ("desconocida", None):
        assert client.exchange("create_claim", "bank:claims:create", pair=pair, ref=bad, status=403) == {
            "code": "consent_required"
        }
    grant = client.exchange("create_claim", "bank:claims:create", pair=pair, ref=ref)
    client.call("/bank/claims", {"pair": foreign}, token=grant, status=403)
    now = time()
    monkeypatch.setattr("cas.time", lambda: now + 121)
    client.call("/cas/introspect", data, token=client.session, ref=ref, status=403)


def test_bound_approval_expiry_and_revocation(client, claim, key):
    result = client.confirmation(claim)
    confirmation = result["access_token"]
    payload = decode(confirmation, key)
    assert 0 < result["expires_in"] <= 60 and payload["exp"] <= decode(client.session, key)["exp"]
    assert payload["scope"] == "transactions:reverse" and payload["purpose"] == "confirmation"
    assert payload["transaction_id"] == "MOV-1007" and payload["amount"] == "899.00"
    client.call("/cas/logout", service="host", token=confirmation, status=403)
    delegated = client.exchange("reverse_transaction", "bank:reverse", token=confirmation, claim_id=claim)
    bank = decode(delegated, key, ORIGIN + "/bank")
    assert bank["exp"] <= payload["exp"] and bank["exp"] - bank["iat"] <= 30
    for field in contracts.http()["mcp"]["confirmation"]["signedBinding"]:
        assert bank[field] == payload[field]
        bad = jwt.encode({**bank, field: "diferente"}, key, algorithm="RS256")
        client.call(f"/bank/claims/{claim}/reversal", token=bad, status=401 if field == "sid" else 403)
    expired = jwt.encode({**payload, "exp": int(time()) - 1}, key, algorithm="RS256")
    client.exchange("reverse_transaction", "bank:reverse", claim_id=claim, token=expired, status=401)
    client.call("/cas/logout", service="host", token=client.session)
    client.call("/cas/introspect", token=confirmation, status=401)
    client.call(f"/bank/claims/{claim}/reversal", token=delegated, status=401)
    fresh = client.exchange("get_transactions", "bank:read", token=client.login()["access_token"])
    assert len(client.call("/bank/transactions", token=fresh, get=True)["transactions"]) == 2


def test_delegation_cannot_widen_the_selected_pair(client, pair, calls):
    ref = client.consent(pair)
    grant = client.exchange("create_claim", "bank:claims:create", pair=pair, ref=ref)
    client.call("/bank/claims", calls["create_claim"][1]["input"], token=grant, status=403)
    client.call("/bank/claims", {**calls["create_claim"][0]["input"], "amount": "899.00"},
                token=grant, status=422)


@pytest.mark.parametrize("client", ["A02"], indirect=True)
def test_two_pairs_of_same_attention_are_isolated(client, calls):
    first, second = [sample["input"]["pair"] for sample in calls["verify_payment"][1:]]
    ref = client.consent(first)
    client.exchange("create_claim", "bank:claims:create", pair=second, ref=ref, status=403)
    summary = client.exchange("summarize_case", "bank:read", pair=first)
    rows = client.call("/bank/transactions", token=summary, get=True)["transactions"]
    assert {row["transaction_id"] for row in rows} == set(first.values())
    payment = client.exchange("summarize_case", "payments:verify", pair=first)
    client.call("/payments/verify", {"pair": second}, token=payment, status=403)
    claim = client.register(first, verification_id="VER-0002")
    other = client.register(second)
    read = client.exchange("notify_customer", "bank:claims:read", claim_id=claim["claim_id"])
    client.call(f"/bank/claims/{other['claim_id']}/notification-context",
                token=read, get=True, status=403)


def test_customer_services_offer_only_the_demo_contract(configured, monkeypatch):
    monkeypatch.delenv("OPA_POLICY_FILE")
    for customer in ("A", "B"):
        monkeypatch.setenv(f"FRAUD_CUSTOMER_{customer}_PASSWORD", token_urlsafe())
    routes = set()
    for route in create_app().routes:
        assert hasattr(route, "path") and isinstance(route.path, str)
        assert hasattr(route, "methods") and isinstance(route.methods, set)
        routes.update((method, route.path) for method in route.methods)
    expected = contracts.read(contracts.CONTRACTS / "http.v1.json")["services"]
    assert routes == {(entry["method"], entry["path"]) for entry in expected}


def test_channel_exchange_is_host_only_and_cannot_extend_a_session(client, key, monkeypatch):
    a, b = token_urlsafe(), token_urlsafe()
    monkeypatch.delenv("OPA_POLICY_FILE")
    monkeypatch.setenv("FRAUD_CUSTOMER_A_PASSWORD", a)
    monkeypatch.setenv("FRAUD_CUSTOMER_B_PASSWORD", b)
    client.app = create_app()
    data = {"username": "cliente-a", "password": a}
    client.call("/cas/login", data | {"username": "cliente-b"}, service="host", status=401)
    client.call("/cas/login", {"username": "asesor", "password": os.environ["FRAUD_ADVISOR_PASSWORD"]},
                service="host", status=401)
    channel = client.call("/cas/login", data, service="host")["access_token"]
    claims = decode(channel, key, ORIGIN + "/channel")
    assert claims["scope"] == "mcp:exchange"
    client.call("/cas/introspect", token=channel, status=401)
    path = "/cas/exchange/mcp"
    client.call(path, token=channel, service="server", status=403)
    client.call(path, {"customer_id": "CUS-0002"}, token=channel, service="host", status=422)
    for change in ({"exp": int(time()) - 1}, {"iss": ORIGIN}, {"aud": AUDIENCE}):
        invalid = jwt.encode(claims | change, key, algorithm="RS256")
        client.call(path, token=invalid, service="host", status=401)
    deadline = int(time()) + 25
    short = jwt.encode(claims | {"exp": deadline}, key, algorithm="RS256")
    access = client.call(path, token=short, service="host")["access_token"]
    mcp = decode(access, key)
    assert mcp["exp"] <= deadline
    assert mcp["sub"] == claims["sub"] == "CUS-0001"
    assert mcp["sid"] == claims["sid"]
    assert mcp["role"] == claims["role"] == "customer_claims"
    client.call(path, token=access, service="host", status=401)
    client.call("/cas/logout", token=access, service="host")
    client.call(path, token=channel, service="host", status=401)


def test_customer_contract_requires_application_and_rejects_advisor_fields(client, monkeypatch):
    monkeypatch.delenv("OPA_POLICY_FILE")
    password = token_urlsafe()
    monkeypatch.setenv("FRAUD_CUSTOMER_A_PASSWORD", password)
    monkeypatch.setenv("FRAUD_CUSTOMER_B_PASSWORD", token_urlsafe())
    client.app = create_app()
    channel = client.call("/cas/login", {"username": "cliente-a", "password": password}, service="host")
    token = client.call("/cas/exchange/mcp", token=channel["access_token"], service="host")["access_token"]
    operation = {"tool": "get_transactions", "attention_id": "ATT-01"}
    path = "/opa/decision"
    decision = {**operation, "action": "list"}
    for fields in ({}, {"application": "other"}, {"application": "host", "claim_id": "REC-0001"}):
        client.call(path, decision | fields, service="gateway", token=token, status=422)
    client.call("/cas/exchange", {
        **operation, "audience": ORIGIN + "/bank", "scope": "bank:read", "claim_id": "REC-0001",
    }, token=token, status=422)
    assert client.call(path, decision | {"application": "host"}, service="gateway", token=token)["allow"]
    assert not client.call(path, decision | {"application": "inspector"}, service="gateway", token=token)["allow"]


def test_inspector_cannot_borrow_the_hosts_consent_flow(client, pair, monkeypatch, key):
    monkeypatch.delenv("OPA_POLICY_FILE")
    a, b = token_urlsafe(), token_urlsafe()
    monkeypatch.setenv("FRAUD_CUSTOMER_A_PASSWORD", a)
    monkeypatch.setenv("FRAUD_CUSTOMER_B_PASSWORD", b)
    client.app = create_app()
    data = {"username": "cliente-a", "password": a}
    route = "/cas/inspector"
    assert client.request("POST", route, json=data | {"application": "host"}).status_code == 422
    assert client.request("POST", route, json=data | {"password": b}).status_code == 401
    browser = client.request("POST", route, json=data, headers={"Origin": "http://127.0.0.1:8000"})
    assert browser.status_code == 403
    client.call(route, data, service="host", status=403)
    response = client.request("POST", route, json=data)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    token = response.json()["access_token"]
    claims = decode(token, key)
    assert claims["application"] == "inspector"
    assert 0 < claims["exp"] - claims["iat"] <= 120
    client.call("/cas/consents", {"attention_id": client.attention, "pair": pair},
                service="host", token=token, status=403)
