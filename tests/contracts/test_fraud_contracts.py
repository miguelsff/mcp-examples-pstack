import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from jsonschema import Draft202012Validator


CONTRACTS = Path(__file__).resolve().parents[2] / "contracts/fraud"


def load_fixture(name):
    with (CONTRACTS / name).open(encoding="utf-8") as fixture:
        return json.load(fixture)


CATALOG = load_fixture("tools.v1.json")["tools"]
TOOLS = {tool["name"]: tool for tool in CATALOG}
EXAMPLES = load_fixture("examples.v1.json")
HTTP = load_fixture("http.v1.json")


def validator(tool, schema):
    return Draft202012Validator(
        TOOLS[tool][schema], format_checker=Draft202012Validator.FORMAT_CHECKER
    )


def test_customer_catalog_only_registers_confirmed_cases_for_the_authorized_client():
    assert len(CATALOG) == len(TOOLS) == 5
    assert TOOLS.keys() == HTTP["mcp"]["permissions"].keys() == EXAMPLES["calls"].keys()
    claim, = EXAMPLES["calls"]["create_claim"]
    customer, = [row for row in EXAMPLES["attentions"] if row["username"] == "cliente-a"]
    assert claim["attention_id"] == customer["attention_id"] == "ATT-01"
    assert {row["username"] for row in EXAMPLES["attentions"]} == {"cliente-a", "cliente-b"}
    assert claim["output"]["status"] == "awaiting_confirmation"
    for status in ("unknown", None, 1):
        assert not validator("create_claim", "outputSchema").is_valid({**claim["output"], "status": status})


def test_catalog_signatures_and_annotations():
    signatures = {
        "get_transactions": (
            {"date_from", "date_to"}, set(), {"transactions"}, (True, False)
        ),
        "detect_duplicates": (
            {"transactions"}, {"transactions"}, {"candidates"}, (True, False)
        ),
        "verify_payment": (
            {"pair"}, {"pair"}, {"verdict", "verification_id"}, (True, True)
        ),
        "summarize_case": (
            {"pair", "verification_id", "expected_verdict"}, {"pair"}, {"summary", "source"}, (True, True)
        ),
        "create_claim": (
            {"pair", "verification_id", "summary"},
            {"pair"},
            {"claim_id", "status"},
            (False, False, False, True),
        ),
    }
    assert TOOLS.keys() == signatures.keys() == EXAMPLES["calls"].keys()
    for tool in CATALOG:
        assert tool.keys() == {"name", "title", "description", "inputSchema", "outputSchema", "annotations"}
        assert tool["title"].strip() and tool["description"].strip()
    for name, (input_fields, required_fields, output_fields, hints) in signatures.items():
        tool = TOOLS[name]
        assert set(tool["inputSchema"]["properties"]) == input_fields
        assert set(tool["inputSchema"].get("required", [])) == required_fields
        assert set(tool["outputSchema"]["properties"]) == output_fields
        required_output = output_fields - {"verification_id"}
        assert set(tool["outputSchema"]["required"]) == required_output

        hint_names = ["readOnlyHint", "openWorldHint"]
        if not hints[0]:
            hint_names.extend(["destructiveHint", "idempotentHint"])
        assert tool["annotations"] == dict(zip(hint_names, hints, strict=True))

        for field in ("inputSchema", "outputSchema"):
            Draft202012Validator.check_schema(tool[field])
            assert tool[field]["additionalProperties"] is False


def test_all_call_examples_validate_against_catalog():
    for name, calls in EXAMPLES["calls"].items():
        assert calls, name
        for call in calls:
            validator(name, "inputSchema").validate(call["input"])
            validator(name, "outputSchema").validate(call["output"])


def test_untrusted_extra_fields_are_rejected():
    for name, calls in EXAMPLES["calls"].items():
        for field in ("attention_id", "sid", "consent_ref", "customer_id", "amount"):
            injected_input = {**calls[0]["input"], field: "unexpected"}
            assert not validator(name, "inputSchema").is_valid(injected_input), (name, field)

    sample = EXAMPLES["calls"]["create_claim"][0]["input"]
    with_extra_pair_field = {**sample, "pair": {**sample["pair"], "amount": "899.00"}}
    assert not validator("create_claim", "inputSchema").is_valid(with_extra_pair_field)


def test_amounts_are_decimal_strings_with_two_digits():
    transaction = EXAMPLES["transactions"][0]
    schema = validator("get_transactions", "outputSchema")
    for amount in (-899, -899.0, "-899", "-899.0", "-8.99e2", "-899.00\n"):
        assert not schema.is_valid({"transactions": [{**transaction, "amount": amount}]}), amount
    for movement in EXAMPLES["transactions"]:
        assert Decimal(movement["amount"]) < 0
        assert datetime.fromisoformat(movement["posted_at"]).utcoffset() is not None


def test_attention_examples_are_isolated():
    attentions = {row["attention_id"]: row for row in EXAMPLES["attentions"]}
    transactions = {row["transaction_id"]: row for row in EXAMPLES["transactions"]}
    assert set(attentions) == {"ATT-01", "ATT-02"}
    assert EXAMPLES["securityContexts"] == [
        {"sub": "CUS-0001", "sid": "S-DEMO-01", "attention_id": "ATT-01", "products": ["CARD-0001"]},
        {"sub": "CUS-0002", "sid": "S-DEMO-02", "attention_id": "ATT-02", "products": ["CARD-0002"]},
    ]
    for key in ("username", "sid", "customer_id", "card_id"):
        assert len({row[key] for row in attentions.values()}) == 2

    first, second = (set(row["transaction_ids"]) for row in attentions.values())
    assert first.isdisjoint(second)
    assert first | second == transactions.keys()
    assert len(transactions) == len(EXAMPLES["transactions"])

    for attention in attentions.values():
        for transaction_id in attention["transaction_ids"]:
            assert transactions[transaction_id]["card_id"] == attention["card_id"]

    reads = EXAMPLES["calls"]["get_transactions"]
    assert {call["attention_id"] for call in reads} == attentions.keys()
    for call in reads:
        assigned_ids = attentions[call["attention_id"]]["transaction_ids"]
        assert call["output"]["transactions"] == [transactions[tx_id] for tx_id in assigned_ids]

    for tool in ("verify_payment", "summarize_case", "create_claim"):
        for call in EXAMPLES["calls"][tool]:
            pair = call["input"]["pair"]
            assert pair["original_id"] != pair["disputed_id"]
            assert set(pair.values()) <= set(attentions[call["attention_id"]]["transaction_ids"])


def test_only_the_confirmed_pair_is_registered():
    verifications = EXAMPLES["calls"]["verify_payment"]
    assert {call["output"]["verdict"] for call in verifications} == {"confirmed", "distinct", "inconclusive"}
    evidence, = [row for row in verifications if row["output"]["verdict"] == "confirmed"]
    confirmed, = EXAMPLES["calls"]["create_claim"]
    assert confirmed["attention_id"] == evidence["attention_id"]
    assert confirmed["input"]["pair"] == evidence["input"]["pair"]
    assert confirmed["input"]["verification_id"] == evidence["output"]["verification_id"]
    original, disputed = EXAMPLES["calls"]["get_transactions"][0]["output"]["transactions"]
    assert confirmed["input"]["pair"] == {
        "original_id": original["transaction_id"], "disputed_id": disputed["transaction_id"]
    }
    assert original["transaction_id"] == "MOV-1002"
    assert disputed["transaction_id"] == "MOV-1007"


def test_customer_http_matrix_restricts_delegated_scopes():
    assert len(HTTP["web"]) == 7
    for route in HTTP["services"]:
        if route["path"] in ("/cas/exchange", "/opa/decision"):
            assert route["optional"] == ["pair"]
    permissions = HTTP["mcp"]["permissions"]
    assert all(rule["purpose"] == "session" for rule in permissions.values())
    delegated = {scope for rule in permissions.values() for scope in rule["delegatedScopes"]}
    assert delegated == {route["scope"] for route in HTTP["services"] if "scope" in route}


def test_customer_http_matrix_preserves_private_consent():
    web = {(route["method"], route["path"]): route for route in HTTP["web"]}
    services = {(route["method"], route["path"]): route for route in HTTP["services"]}
    assert len(web) == len(HTTP["web"]) == 7
    assert web["GET", "/api/chat/examples"]["auth"] == ["session"]
    assert services["GET", "/foundry/scenarios"]["callers"] == ["host"]
    assert len(services) == len(HTTP["services"])
    assert all(route["callers"] == ["browser"] for route in web.values())
    assert all("browser" not in route["callers"] for route in services.values())
    context = services["POST", "/cas/context"]
    assert context["callers"] == ["server"]
    assert set(context["auth"]) == {"service", "mcp_bearer"}
    assert context["required"] == ["attention_id"] and context["optional"] == ["pair"]

    consent = web["POST", "/api/chat/consent"]
    assert set(consent["required"]) == {"conversation_id", "proposal_id", "accepted"}
    assert set(consent["auth"]) == {"session", "csrf", "origin"}

    route = services["POST", "/cas/consents"]
    assert route["callers"] == ["host"]
    assert set(route["auth"]) == {"service", "session"}
    assert set(route["required"]) == {"attention_id", "pair"}

    mcp = HTTP["mcp"]
    assert mcp["gatewayPath"] == "/tools" and mcp["serverPath"] == "/mcp"
    assert mcp["audience"] == HTTP["origins"]["gateway"] + mcp["gatewayPath"]
    assert mcp["headers"]["consent"] == "X-Consent-Ref"
    assert mcp["headers"]["bearer"] == "Authorization"

    permissions = mcp["permissions"]
    assert mcp["listScope"] == "tools:list"
    assert permissions["create_claim"]["scope"] == "claims:create"


def test_error_matrix_distinguishes_authentication_policy_and_conflict():
    errors = {entry["code"]: entry for entry in HTTP["errors"]}
    assert len(errors) == len(HTTP["errors"])
    assert errors["invalid_credentials"]["http"] == 401
    assert errors["forbidden"]["http"] == 403
    assert errors["invalid_input"]["mcp"] == {"jsonRpcCode": -32602}
    assert errors["consent_required"]["mcp"] == {"toolError": True}
    assert errors["proposal_stale"]["http"] == 409
    assert errors["dependency_unavailable"]["http"] == 503


def test_each_tool_can_delegate_only_its_own_scopes():
    expected = {
        "get_transactions": ("transactions:read", {"bank:read"}, set()),
        "detect_duplicates": ("transactions:read", set(), set()),
        "verify_payment": ("payments:verify", {"payments:verify"}, {"pair"}),
        "summarize_case": ("cases:summarize", {"bank:read", "payments:verify"}, {"pair"}),
        "create_claim": ("claims:create", {"bank:claims:create"}, {"pair"}),
    }
    permissions = HTTP["mcp"]["permissions"]
    assert permissions.keys() == expected.keys()
    for name, (scope, delegated, required) in expected.items():
        rule = permissions[name]
        assert rule["scope"] == scope
        assert set(rule["delegatedScopes"]) == delegated, name
        assert set(rule.get("exchangeRequired", [])) == required, name
    assert permissions["create_claim"]["proofHeader"] == HTTP["mcp"]["headers"]["consent"]
