import httpx
import pytest

pytestmark = pytest.mark.anyio


async def test_unrelated_permissions_cannot_list_or_invoke_tools(demo):
    headers = await demo.connect(scope="tools:list unrelated:read")
    assert (await demo.rpc("tools/list", headers)).json()["result"]["tools"] == []
    for name in demo.tools:
        assert (await demo.call(headers, name))["error"]["code"] == -32003


async def test_contract_and_calls(demo):
    headers = await demo.connect()
    catalog = (await demo.rpc("tools/list", headers)).json()["result"]["tools"]
    assert {entry["name"] for entry in catalog} == demo.tools.keys()
    for entry in catalog:
        name = entry["name"]
        spec = demo.tools[name]
        assert {key: entry[key] for key in spec} == spec
        proof = {"X-Consent-Ref": "consent"} if name == "create_claim" else {}
        result = (await demo.call(headers | proof, name))["result"]
        assert not result["isError"], result
        assert result["structuredContent"] == demo.outputs[name]
    assert (await demo.client.delete("/mcp", headers=headers)).is_success


async def test_forbidden_and_bad_input(demo):
    headers = await demo.connect()
    assert (await demo.call(headers, "create_claim"))["result"]["isError"]
    for name, args in [
        ("get_transactions", {"date_to": "2026-01-01", "date_from": "2026-01-02"}),
        ("get_transactions", {"date_from": None}),
        ("verify_payment", {"pair": {"original_id": "1", "disputed_id": "1"}}),
    ]:
        assert (await demo.call(headers, name, args))["error"]["code"] == -32602
    assert not any(path in ("/cas/context", "/cas/exchange", "/payments/verify") for _, path, *_ in demo.requests)


async def test_lost_claim_reply_never_retries_or_assumes_rejection(demo):
    demo.overrides["POST", "/bank/claims"] = httpx.ReadTimeout("lost response")
    headers = await demo.connect()
    result = (await demo.call(headers | {"X-Consent-Ref": "consent"}, "create_claim"))["result"]
    assert result["isError"] and "structuredContent" not in result
    assert result["content"][0]["text"] == "outcome_unknown"
    assert sum(path == "/bank/claims" for _, path, *_ in demo.requests) == 1


async def test_bank_and_payment_failures_in_the_same_session(demo):
    headers = await demo.connect()
    demo.overrides["GET", "/bank/transactions"] = httpx.Response(503)
    assert (await demo.call(headers, "get_transactions"))["result"]["isError"]
    demo.overrides["POST", "/payments/verify"] = httpx.ReadTimeout("payments")
    result = (await demo.call(headers, "verify_payment"))["result"]
    assert sum(path == "/payments/verify" for _, path, *_ in demo.requests) == 1
    assert result["isError"] and "structuredContent" not in result
    assert result["content"][0]["text"] == "upstream_unavailable"


@pytest.mark.parametrize("demo", ["ollama"], indirect=True)
@pytest.mark.parametrize("response,source", [
    (httpx.ConnectError("offline"), None),
    (httpx.Response(200, json={"message": {"content": "Se abonó otro monto."}}), None),
    (httpx.Response(200, json={
        "message": {"content": "Una sola compra generó dos cargos de {importe}."}
    }), "ollama"),
])
async def test_explicit_ollama_summary_without_fallback(demo, response, source):
    demo.overrides["POST", "/api/chat"] = response
    result = (await demo.call(await demo.connect(), "summarize_case"))["result"]
    if source is None:
        assert result["isError"] and "structuredContent" not in result
        assert result["content"][0]["text"] == "upstream_unavailable"
    else:
        assert result["structuredContent"]["source"] == source
        assert "899.00" in result["structuredContent"]["summary"]
    assert [path for _, path, *_ in demo.requests if path in ("/api/chat", "/foundry/summary")] == ["/api/chat"]
    prompt = " ".join(item["content"] for item in demo.requests[-1][2]["messages"])
    assert all(secret not in prompt for secret in ("MOV-", "CARD-", "VER-", "899"))


async def test_summary_rejects_unverified_data(demo):
    headers = await demo.connect()
    inputs = demo.inputs["summarize_case"]
    for changes in [
        {"verification_id": "VER-other"},
        {"pair": {"original_id": "MOV-1002", "disputed_id": "MOV-2002"}},
    ]:
        response = await demo.call(headers, "summarize_case", inputs | changes)
        assert response["error"]["code"] == -32003
    summary = await demo.call(headers, "summarize_case", {"pair": inputs["pair"]})
    assert "Falta evidencia" in summary["result"]["structuredContent"]["summary"]


async def test_invalid_exchange_cannot_reach_bank(demo):
    headers = await demo.connect()
    demo.overrides["POST", "/cas/exchange"] = httpx.Response(
        200, json={"token_type": "Bearer", "access_token": "delegated", "expires_in": 31},
    )
    response = await demo.rpc("tools/call", headers, {"name": "get_transactions"})
    assert response.status_code == 503
    assert not any(path.startswith("/bank") for _, path, *_ in demo.requests)


async def test_unexpected_bank_fields_never_leave_server(demo, caplog):
    demo.overrides["GET", "/bank/transactions"] = httpx.Response(
        200, json={"transactions": [], "internal": "sensitive-detail"},
    )
    result = (await demo.call(await demo.connect(), "get_transactions"))["result"]
    assert result["isError"] and "sensitive-detail" not in str(result) + caplog.text


@pytest.mark.parametrize("name,method,path", [
    ("get_transactions", "GET", "/bank/transactions"),
    ("verify_payment", "POST", "/payments/verify"),
])
@pytest.mark.parametrize("failure,classification", [
    (httpx.Response(503, json={"message": "sensitive-detail"}), "transient"),
    (httpx.ReadTimeout("sensitive-detail"), "transient"),
    (httpx.Response(200, json={"transactions": "sensitive-detail"}), "permanent"),
    (RuntimeError("sensitive-detail"), "permanent"),
])
async def test_execution_errors_are_classified_without_retry_or_fallback(
    demo, name, method, path, failure, classification, caplog,
):
    demo.overrides[method, path] = failure
    result = (await demo.call(await demo.connect(), name))["result"]
    assert result["isError"] and "structuredContent" not in result
    assert result["content"][0]["text"] == "upstream_unavailable"
    assert sum(url == path for _, url, *_ in demo.requests) == 1
    assert "sensitive-detail" not in str(result) + caplog.text
    assert any(
        "request=" in line and f"operation={name}" in line
        and f"classification={classification}" in line for line in caplog.messages
    )


@pytest.mark.parametrize("response", [
    httpx.ReadTimeout("private details"),
    httpx.Response(200, json={"summary": "Se verificaron dos compras diferentes."}),
    httpx.Response(503, json={"error": "private details"}),
])
async def test_model_failure_is_an_execution_error_not_a_summary(demo, response):
    demo.overrides["POST", "/foundry/summary"] = response
    result = (await demo.call(await demo.connect(), "summarize_case"))["result"]
    assert result["isError"] and "structuredContent" not in result
    assert result["content"][0]["text"] == "upstream_unavailable"
    assert [path for _, path, *_ in demo.requests if path in ("/api/chat", "/foundry/summary")] == [
        "/foundry/summary",
    ]
