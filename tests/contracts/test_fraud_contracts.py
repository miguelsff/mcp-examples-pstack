import json
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from jsonschema import Draft202012Validator


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from advisor import contracts as advisor

CONTRACTS = advisor.CONTRACTS


def load_fixture(name):
    with (CONTRACTS / name).open(encoding="utf-8") as fixture:
        return json.load(fixture)


CATALOG = load_fixture("tools.v1.json")["tools"]
TOOLS = {tool["name"]: tool for tool in CATALOG}
EXAMPLES = load_fixture("examples.v1.json")
HTTP = load_fixture("http.v1.json")


ADVISOR_TOOLS = {tool["name"]: tool for tool in advisor.catalog()}
ADVISOR_CALLS = advisor.calls()
ADVISOR_HTTP = advisor.http()


def validator(tool, schema, tools=TOOLS):
    return Draft202012Validator(
        tools[tool][schema], format_checker=Draft202012Validator.FORMAT_CHECKER
    )


def test_customer_catalog_only_registers_confirmed_cases_for_the_authorized_client():
    assert len(CATALOG) == len(TOOLS) == 5
    assert TOOLS.keys() == HTTP["mcp"]["permissions"].keys() == EXAMPLES["calls"].keys()
    claim, = EXAMPLES["calls"]["create_claim"]
    customer, = [row for row in EXAMPLES["attentions"] if row["username"] == "cliente-a"]
    assert claim["attention_id"] == customer["attention_id"] == "ATT-01"
    assert {row["username"] for row in EXAMPLES["attentions"]} == {"cliente-a", "cliente-b"}
    assert claim["output"]["status"] == "awaiting_confirmation"
    for status in ("pending_review", "resolved_no_duplicate", "reversed"):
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
    assert_signatures(TOOLS, signatures)


def test_isolated_advisor_extension_signatures():
    signatures = {
        "reverse_transaction": (
            {"claim_id"},
            {"claim_id"},
            {"reversal_id", "amount", "currency"},
            (False, False, True, True),
        ),
        "notify_customer": (
            {"claim_id"}, {"claim_id"}, {"notification_id", "status"}, (False, True, False, False)
        ),
    }
    assert ADVISOR_TOOLS.keys() == ADVISOR_CALLS.keys() == TOOLS.keys() | signatures.keys()
    assert_signatures(ADVISOR_TOOLS, signatures)


def assert_signatures(tools, signatures):
    for name, (input_fields, required_fields, output_fields, hints) in signatures.items():
        tool = tools[name]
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
    for tools, samples in [(TOOLS, EXAMPLES["calls"]), (ADVISOR_TOOLS, ADVISOR_CALLS)]:
        for name, calls in samples.items():
            assert calls, name
            for call in calls:
                validator(name, "inputSchema", tools).validate(call["input"])
                validator(name, "outputSchema", tools).validate(call["output"])


def test_untrusted_extra_fields_are_rejected():
    for name, calls in ADVISOR_CALLS.items():
        for field in ("attention_id", "sid", "consent_ref", "approval_ref", "approved", "amount"):
            injected_input = {**calls[0]["input"], field: "unexpected"}
            assert not validator(name, "inputSchema", ADVISOR_TOOLS).is_valid(injected_input), (name, field)

    sample = EXAMPLES["calls"]["create_claim"][0]["input"]
    with_extra_pair_field = {**sample, "pair": {**sample["pair"], "amount": "899.00"}}
    assert not validator("create_claim", "inputSchema").is_valid(with_extra_pair_field)


def test_amounts_are_decimal_strings_with_two_digits():
    reversal = ADVISOR_CALLS["reverse_transaction"][0]["output"]
    schema = validator("reverse_transaction", "outputSchema", ADVISOR_TOOLS)
    for amount in (899, 899.0, "-899.00", "0.00", "899", "899.0", "8.99e2", "899.00\n"):
        assert not schema.is_valid({**reversal, "amount": amount}), amount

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
        for call in ADVISOR_CALLS[tool]:
            pair = call["input"]["pair"]
            assert pair["original_id"] != pair["disputed_id"]
            assert set(pair.values()) <= set(attentions[call["attention_id"]]["transaction_ids"])


def test_advisor_verdict_examples_match_claim_states_and_reversal():
    expected_states = {
        "confirmed": "awaiting_confirmation",
        "distinct": "resolved_no_duplicate",
        "inconclusive": "pending_review",
    }
    verifications = EXAMPLES["calls"]["verify_payment"]
    claims = ADVISOR_CALLS["create_claim"]
    assert len(verifications) == len(claims) == len(expected_states)
    assert {call["output"]["verdict"] for call in verifications} == expected_states.keys()

    for verification in verifications:
        claim, = [
            row for row in claims
            if row["attention_id"] == verification["attention_id"]
            and row["input"]["pair"] == verification["input"]["pair"]
        ]
        evidence = verification["output"]
        assert claim["input"].get("verification_id") == evidence.get("verification_id")
        assert claim["output"]["status"] == expected_states[evidence["verdict"]]
    confirmed, = [row for row in claims if row["output"]["status"] == "awaiting_confirmation"]

    reversal, = ADVISOR_CALLS["reverse_transaction"]
    notification, = ADVISOR_CALLS["notify_customer"]
    for call in (reversal, notification):
        assert call["attention_id"] == confirmed["attention_id"]
        assert call["input"]["claim_id"] == confirmed["output"]["claim_id"]
    original, disputed = EXAMPLES["calls"]["get_transactions"][0]["output"]["transactions"]
    assert confirmed["input"]["pair"] == {
        "original_id": original["transaction_id"], "disputed_id": disputed["transaction_id"]
    }
    assert original["transaction_id"] == "MOV-1002"
    assert disputed["transaction_id"] == "MOV-1007"
    assert reversal["output"] == {"reversal_id": "EXT-0001", "amount": "899.00", "currency": "PEN"}
    assert Decimal(reversal["output"]["amount"]) == -Decimal(disputed["amount"])


def test_customer_http_matrix_does_not_delegate_advisor_operations():
    assert len(HTTP["web"]) == 7
    assert not any("/advisor/" in route["path"] for route in HTTP["web"])
    assert "confirmation" not in HTTP["mcp"]
    for route in HTTP["services"]:
        if route["path"] in ("/cas/exchange", "/opa/decision"):
            assert route["optional"] == ["pair"]
    permissions = HTTP["mcp"]["permissions"]
    assert all(rule["purpose"] == "session" for rule in permissions.values())
    delegated = {scope for rule in permissions.values() for scope in rule["delegatedScopes"]}
    assert delegated == {route["scope"] for route in HTTP["services"] if "scope" in route}


def test_advisor_http_matrix_preserves_private_consent_and_confirmation():
    web = {(route["method"], route["path"]): route for route in ADVISOR_HTTP["web"]}
    services = {(route["method"], route["path"]): route for route in ADVISOR_HTTP["services"]}
    assert len(web) == len(ADVISOR_HTTP["web"]) == 10
    assert web["GET", "/api/chat/examples"]["auth"] == ["session"]
    assert services["GET", "/foundry/scenarios"]["callers"] == ["host"]
    assert len(services) == len(ADVISOR_HTTP["services"])
    assert all(route["callers"] == ["browser"] for route in web.values())
    assert all("browser" not in route["callers"] for route in services.values())
    context = services["POST", "/cas/context"]
    assert context["callers"] == ["server"]
    assert set(context["auth"]) == {"service", "mcp_bearer"}
    assert context["required"] == ["attention_id"] and context["optional"] == ["pair"]

    consent = web["POST", "/api/chat/consent"]
    confirm = web["POST", "/api/advisor/claims/{claim_id}/confirm"]
    assert set(consent["required"]) == {"conversation_id", "proposal_id", "accepted"}
    assert set(consent["auth"]) == set(confirm["auth"]) == {"session", "csrf", "origin"}
    assert "required" not in confirm and "optional" not in confirm

    for path, fields in (
        ("/cas/consents", {"attention_id", "pair"}),
        ("/cas/confirmations", {"attention_id", "claim_id"}),
    ):
        route = services["POST", path]
        assert route["callers"] == ["host"]
        assert set(route["auth"]) == {"service", "session"}
        assert set(route["required"]) == fields

    mcp = ADVISOR_HTTP["mcp"]
    assert mcp["gatewayPath"] == "/tools" and mcp["serverPath"] == "/mcp"
    assert mcp["audience"] == ADVISOR_HTTP["origins"]["gateway"] + mcp["gatewayPath"]
    assert mcp["headers"]["consent"] == "X-Consent-Ref"
    assert mcp["headers"]["bearer"] == "Authorization"

    permissions = mcp["permissions"]
    assert permissions.keys() == ADVISOR_TOOLS.keys()
    assert mcp["listScope"] == "tools:list"
    ordinary = {tool for tool, rule in permissions.items() if rule["purpose"] == "session"}
    assert ordinary == ADVISOR_TOOLS.keys() - {"reverse_transaction"}
    assert permissions["create_claim"]["scope"] == "claims:create"
    assert permissions["reverse_transaction"]["purpose"] == "confirmation"
    assert permissions["reverse_transaction"]["scope"] == "transactions:reverse"

    for path in ("/cas/exchange", "/opa/decision"):
        assert set(services["POST", path]["optional"]) == {"pair", "claim_id"}
    assert services["POST", "/bank/claims/{claim_id}/reversal"]["scope"] == "bank:reverse"
    assert services["GET", "/bank/claims/{claim_id}/reversal"]["scope"] == "bank:claims:read"
    permitted_scopes = {scope for rule in permissions.values() for scope in rule["delegatedScopes"]}
    assert permitted_scopes == {route["scope"] for route in services.values() if "scope" in route}


def test_error_matrix_distinguishes_authentication_policy_and_conflict():
    errors = {entry["code"]: entry for entry in ADVISOR_HTTP["errors"]}
    assert len(errors) == len(ADVISOR_HTTP["errors"])
    assert errors["invalid_credentials"]["http"] == 401
    assert errors["forbidden"]["http"] == 403
    assert errors["invalid_input"]["mcp"] == {"jsonRpcCode": -32602}
    assert errors["consent_required"]["mcp"] == {"toolError": True}
    assert errors["claim_not_reversible"]["http"] == 409
    assert errors["proposal_stale"]["http"] == 409
    assert errors["dependency_unavailable"]["http"] == 503



def test_each_tool_can_delegate_only_its_own_scopes():
    expected = {
        "get_transactions": ("transactions:read", {"bank:read"}, set()),
        "detect_duplicates": ("transactions:read", set(), set()),
        "verify_payment": ("payments:verify", {"payments:verify"}, {"pair"}),
        "summarize_case": ("cases:summarize", {"bank:read", "payments:verify"}, {"pair"}),
        "create_claim": ("claims:create", {"bank:claims:create"}, {"pair"}),
        "reverse_transaction": (
            "transactions:reverse", {"bank:reverse", "bank:claims:read"}, {"claim_id"}
        ),
        "notify_customer": (
            "notifications:send",
            {"bank:claims:read", "messages:send", "messages:read"},
            {"claim_id"},
        ),
    }
    permissions = ADVISOR_HTTP["mcp"]["permissions"]
    assert permissions.keys() == expected.keys()
    for name, (scope, delegated, required) in expected.items():
        rule = permissions[name]
        assert rule["scope"] == scope
        assert set(rule["delegatedScopes"]) == delegated, name
        assert set(rule.get("exchangeRequired", [])) == required, name
    assert permissions["create_claim"]["proofHeader"] == ADVISOR_HTTP["mcp"]["headers"]["consent"]


def test_reversal_requires_same_signed_approval_through_exchange():
    confirmation = ADVISOR_HTTP["mcp"]["confirmation"]
    binding = {
        "approval_ref", "sub", "sid", "attention_id", "claim_id",
        "transaction_id", "amount", "currency",
    }
    assert set(confirmation["signedBinding"]) == binding
    assert confirmation["scope"] == "transactions:reverse"
    assert confirmation["purpose"] == "confirmation"
    assert confirmation["maxAgeSeconds"] == 60
    delegation = confirmation["delegation"]
    assert set(delegation["preserve"]) == binding
    assert delegation["audience"] == ADVISOR_HTTP["origins"]["mocks"] + "/bank"
    assert delegation["scope"] == "bank:reverse"
    assert delegation["maxAgeSeconds"] == 30
    assert confirmation["consumeOnce"] == "approval_ref"
    assert confirmation["idempotencyKey"] == "transaction_id"
