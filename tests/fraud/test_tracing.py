"""Recorrido real del chat: comprobar los eventos contra las llamadas recibidas."""
import asyncio
import json
import logging
import os
import re
from pathlib import Path
from shutil import copyfile

import pytest
import yaml
from fastapi.responses import JSONResponse

from customer_stack import customers as customers
from customer_stack import chat as chat
from customer_stack import ROOT, chat_session

pytestmark = pytest.mark.asyncio


async def query(client):
    return await client.post("/api/chat/messages", json={"text": "Me cobraron dos veces"})


def steps(response):
    return json.loads(response.headers["X-Trace-Steps"])


@pytest.mark.parametrize("prefix", ["", "/demo"])
@pytest.mark.parametrize("path,component,operation", [
    ("/foundry/scenarios", "Foundry", "scenarios"),
    ("/cas/introspect", "CAS", "introspect"),
    ("/cas/consents", "CAS", "consents"),
])
async def test_timeout_records_one_failed_service_attempt(
    customers, monkeypatch, tmp_path, path, component, operation, prefix,
):
    customers.mocks += prefix
    copyfile(ROOT / "mcp-host/config/application-test.yaml", tmp_path / "application-test.yaml")
    (tmp_path / "application.yaml").write_text(
        "http: {port: 8000}\nmcp: {timeout_seconds: 0.5, scenario_reads: [get_transactions, detect_duplicates]}\n"
        "llm: {timeout_seconds: 0.5}\nlogging: {level: INFO}\n", encoding="utf-8",
    )
    async with chat_session(customers, monkeypatch, tmp_path) as session, session() as client:
        if operation == "consents":
            proposal = (await query(client)).raise_for_status().json()
            body = {key: proposal[key] for key in ("proposal_id", "conversation_id")}
        customers.delay[path] = 1.0
        customers.received.clear()
        if operation == "consents":
            failed = await client.post("/api/chat/consent", json={**body, "accepted": True})
        else:
            failed = await query(client)
    assert failed.status_code == 503
    route = steps(failed)
    assert route[-1][:2] == [component, operation]
    assert route[-1][2] > 0 and route[-1][3] == "error"
    assert sum(step[:2] == [component, operation] for step in route) == 1
    assert [url for url, _ in customers.received].count(path) == 1
    assert customers.ledger.claim_count == 0


@pytest.mark.parametrize("failure", [
    JSONResponse({"detail": "PRIVATE-MODEL-ERROR"}, status_code=503),
    JSONResponse({"error": "PRIVATE-MODEL-ERROR"}, status_code=404),
    JSONResponse({"message": {"content": "PRIVATE-MODEL-ERROR"}}),
], ids=["unavailable", "model-not-found", "invalid-proposal"])
async def test_local_model_proposals_match_the_requests_received(customers, tmp_path, monkeypatch, failure):
    monkeypatch.setenv("APP_PROFILE", "local")
    source = ROOT / "mcp-host/config"
    copyfile(source / "application.yaml", tmp_path / "application.yaml")
    local = "application-local.yaml"
    config = yaml.safe_load((source / local).read_text(encoding="utf-8"))
    config["llm"]["provider"] = "ollama"
    config["llm"]["ollama"]["base_url"] = customers.mocks
    (tmp_path / local).write_text(yaml.safe_dump(config), encoding="utf-8")
    customers.overrides["/api/chat"] = [
        JSONResponse({"message": {"content": '{"action":"get_transactions"}'}}),
        failure,
    ]
    async with chat_session(customers, monkeypatch, tmp_path) as session, session() as client:
        failed = await query(client)
    assert failed.status_code == 503
    assert [path for path, _ in customers.received].count("/api/chat") == 2
    assert [s[3] for s in steps(failed) if s[:2] == ["Ollama", "proposal"]] == ["ok", "error"]
    assert steps(failed)[-1][:2] == ["Ollama", "proposal"]
    assert "PRIVATE-MODEL-ERROR" not in str(steps(failed)) + failed.text


async def test_opa_denial_ends_at_gateway_before_execution(chat, customers, tmp_path, monkeypatch):
    # Permitir descubrimiento y exigir un recurso ausente solo en la invocación.
    policy = tmp_path / "access.yaml"
    policy.write_text("""tools:
  get_transactions:
    roles: [customer_claims]
    applications: [host]
    environments: [test]
    scope: transactions:read
    resource: pair
  detect_duplicates:
    roles: [customer_claims]
    applications: [host]
    environments: [test]
    scope: transactions:read
""", encoding="utf-8")
    monkeypatch.setenv("OPA_POLICY_FILE", str(policy))
    async with chat() as client:
        customers.requests.clear()
        denied = await query(client)
    assert denied.status_code == 403 and denied.json() == {"code": "forbidden"}
    assert customers.calls == ["get_transactions"]
    assert customers.requests == []
    route = steps(denied)
    assert route[-2][:2] == ["OPA", "call"]
    assert route[-1][:2] == ["Gateway", "authorize get_transactions"]
    assert [step[3] for step in route[-2:]] == ["denied", "denied"]
    assert not any(c == "Server" and op != "tools/list" for c, op, *_ in route)
    assert not any(c == "Bank" for c, *_ in route)


@pytest.mark.parametrize("customers", [{"GATEWAY_LIMITS__MAX_BODY_BYTES": "400"}], indirect=True)
async def test_body_limit_ends_at_gateway_before_detection(chat, customers, caplog):
    caplog.set_level(logging.INFO)
    async with chat() as client:
        failed = await query(client)
    assert failed.status_code == 503 and failed.json() == {"code": "upstream_unavailable"}
    assert customers.calls == ["get_transactions"]
    assert not customers.payment_pairs and not customers.summary_requests
    route = steps(failed)
    assert not any(op == "execute detect_duplicates" for _, op, *_ in route)
    component, operation, duration, result = route[-1]
    assert (component, operation, result) == ("Gateway", "body_limit detect_duplicates", "denied")
    assert duration >= 0
    rid = failed.headers["X-Request-Id"]
    assert any(
        record.name.startswith("mcp_gateway")
        and f"request={rid} component=Gateway operation=body_limit result=denied" in record.getMessage()
        for record in caplog.records
    )
    for private in ("MOV-1002", "CARD-0001", "Electro Perú", "Me cobraron dos veces"):
        assert private not in str(route) + caplog.text + failed.text


async def test_each_authorized_read_has_an_observed_service_call(chat, customers):
    async with chat() as client:
        customers.requests.clear()
        response = await query(client)
    response.raise_for_status()
    route = steps(response)
    assert route[0][:2] == ["Host", "messages"]
    assert all(result in {"ok", "hidden"} and 0 <= duration < 30000
               for _, _, duration, result in route)
    operations = [(component, op) for component, op, *_ in route]
    assert operations.count(("Foundry", "scenarios")) == len(customers.foundry_requests) == 1
    assert operations.count(("Foundry", "summary")) == len(customers.summary_requests) == 1
    assert operations.count(("Payments", "verify")) == len(customers.payment_pairs) == 1
    assert ("Gateway", "tools/list") in operations
    assert ("Server", "tools/list") in operations
    start = operations.index(("Gateway", "authorize get_transactions"))
    assert operations[start - 1:start + 7] == [
        ("OPA", "call"), ("Gateway", "authorize get_transactions"),
        ("CAS", "introspect"), ("CAS", "context"), ("Server", "ownership get_transactions"),
        ("CAS", "exchange"), ("Bank", "read"), ("Server", "execute get_transactions"),
    ]
    assert operations.count(("Bank", "read")) == len(customers.bank_reads) > 0
    assert operations.count(("CAS", "context")) == sum(
        path == "/cas/context" for path, *_ in customers.requests
    )
    assert ("Payments", "verify") in operations
    assert operations[-1] == ("Server", "execute summarize_case")


async def test_ownership_denial_ends_at_server_after_gateway_allows_call(chat, customers):
    async with chat() as client:
        customers.products["CUS-0001"].clear()
        customers.requests.clear()
        response = await query(client)
    assert response.status_code == 403
    assert [path for path, *_ in customers.requests] == ["/cas/context"]
    route = steps(response)
    assert [(c, op, result) for c, op, _, result in route[-4:]] == [
        ("Gateway", "authorize get_transactions", "ok"), ("CAS", "introspect", "ok"),
        ("CAS", "context", "ok"), ("Server", "ownership get_transactions", "denied"),
    ]
    assert not any(op.startswith("execute") for _, op, *_ in route)


async def test_simultaneous_chats_are_correlated_in_panel_logs_and_services(chat, customers, caplog):
    caplog.set_level(logging.INFO)
    customers.delay["/cas/context"] = .05
    async with chat() as a, chat("cliente-b") as b:
        customers.products["CUS-0002"].clear()
        customers.received.clear()
        ok, denied = await asyncio.gather(query(a), query(b))
    assert (ok.status_code, denied.status_code) == (200, 403)
    first, second = (response.headers["X-Request-Id"] for response in (ok, denied))
    assert first != second
    assert {rid for _, rid in customers.received} == {first, second}
    assert all(rid == first for path, rid in customers.received if path.startswith("/bank/"))
    for response in (ok, denied):
        rid = response.headers["X-Request-Id"]
        assert re.fullmatch("[a-f0-9]{32}", rid)
        records = [line for line in caplog.messages if f"request={rid}" in line]
        for component, operation, _, result in steps(response):
            assert any(f"component={component} " in line and
                       f"operation={operation} " in line and f"result={result} " in line
                       and "duration_ms=" in line for line in records), (component, operation)
    assert ("Bank", "read") in [(c, o) for c, o, *_ in steps(ok)]
    assert not any(c == "Bank" for c, *_ in steps(denied))


async def test_each_process_logs_only_safe_metadata_even_on_failures(chat, customers, caplog):
    caplog.set_level(logging.INFO)
    prompt = (Path(__file__).resolve().parents[2] /
              "mcp-server/src/mcp_server/features/summarize_case/prompt.md").read_text("utf-8").strip()
    async with chat() as client:
        client.headers["X-Request-Id"] = "SENSITIVE-INPUT"
        ok = await query(client)
        ok.raise_for_status()
        customers.overrides["/bank/transactions"] = JSONResponse({
            "detail": "CLIENTE-PRIVADO", "prompt": prompt, "Authorization": "Bearer TOKEN-PRIVADO",
            "transactions": [{"transaction_id": "MOV-PRIVADO", "amount": "-147.52"}],
        }, status_code=503, headers={"X-Server-Steps": "SENSITIVE-INPUT"})
        failed = await query(client)
    assert failed.status_code == 503
    assert failed.json() == {"code": "upstream_unavailable"}
    assert steps(failed)[-1][1::2] == ["execute get_transactions", "error"]
    emitted = str(ok.headers) + str(failed.headers) + failed.text + caplog.text
    secrets = [value for key, value in os.environ.items()
               if key.startswith("FRAUD_") and key.endswith(("_TOKEN", "_PASSWORD"))]
    for marker in [*secrets, prompt, "TOKEN-PRIVADO", "SENSITIVE-INPUT", "CLIENTE-PRIVADO",
                   "MOV-PRIVADO", "-147.52", "Me cobraron dos veces", "CUS-0001", "CARD-0001",
                   "MOV-1002", "Electro Perú", "-899.00", "eyJ", client.headers["X-CSRF-Token"]]:
        assert marker not in emitted
    for response in (ok, failed):
        rid = response.headers["X-Request-Id"]
        emitters = {entry.name.split(".")[0] for entry in caplog.records
                    if f"request={rid}" in entry.getMessage()}
        assert {"mcp_host", "mcp_gateway", "mcp_server", "simulators"} <= emitters


async def test_unavailable_policy_is_not_shown_as_a_permission_denial(chat, customers):
    customers.overrides["/opa/decision"] = JSONResponse({"private": "OPA-SECRET"}, status_code=503)
    async with chat() as client:
        response = await query(client)
    assert response.status_code == 503
    route = steps(response)
    assert route[-2][0] == "OPA" and route[-2][-1] == "error"
    assert route[-1][:2] == ["Gateway", "tools/list"] and route[-1][-1] == "error"
    assert "OPA-SECRET" not in str(route)
    assert not customers.bank_reads


async def test_hidden_tool_stops_in_host_without_a_gateway_call(chat, customers):
    customers.overrides["/opa/decision"] = JSONResponse({"allow": False})
    async with chat() as client:
        response = await query(client)
    assert response.status_code == 403
    route = steps(response)
    assert route[-1][:2] == ["Host", "catalog"] and route[-1][-1] == "denied"
    assert not any(c == "OPA" and op == "call" for c, op, *_ in route)
    assert not customers.bank_reads


async def test_lost_ownership_denies_consent_without_ending_the_session(chat, customers):
    async with chat() as client:
        proposal = (await query(client)).raise_for_status().json()
        customers.products["CUS-0001"].clear()
        body = {key: proposal[key] for key in ("proposal_id", "conversation_id")}
        denied = await client.post("/api/chat/consent", json={**body, "accepted": True})
        assert denied.status_code == 403 and denied.json() == {"code": "forbidden"}
        assert [(c, op, outcome) for c, op, _, outcome in steps(denied)[-2:]] == [
            ("CAS", "introspect", "ok"), ("CAS", "consents", "denied"),
        ]
        assert "create_claim" not in customers.calls and customers.ledger.claim_count == 0
        assert (await client.get("/api/chat/examples")).status_code == 200


async def test_stale_consent_ends_at_the_host_rejection_after_valid_session(chat, customers):
    async with chat() as client:
        proposal = (await query(client)).json()
        body = {key: proposal[key] for key in ("proposal_id", "conversation_id")}
        cancel = await client.post("/api/chat/consent", json={**body, "accepted": False})
        cancel.raise_for_status()
        customers.received.clear()
        rejected = await client.post("/api/chat/consent", json={**body, "accepted": True})
    assert rejected.status_code == 409 and rejected.json() == {"code": "proposal_stale"}
    assert [path for path, _ in customers.received] == ["/cas/introspect"]
    assert [(c, op, result) for c, op, _, result in steps(rejected)[-2:]] == [
        ("CAS", "introspect", "ok"), ("Host", "proposal_stale", "denied"),
    ]
    assert body["proposal_id"] not in rejected.headers["X-Trace-Steps"]


@pytest.mark.parametrize("customers", [{"GATEWAY_PROXY__TIMEOUT_SECONDS": "0.3"}], indirect=True)
async def test_proxy_timeout_keeps_authorization_and_ends_at_failed_forward(chat, customers, caplog):
    caplog.set_level(logging.INFO)
    customers.delay["/cas/context"] = .8
    async with chat() as client:
        failed = await query(client)
    assert failed.status_code == 503
    assert failed.json() == {"code": "upstream_unavailable"}
    assert [(c, op, result) for c, op, _, result in steps(failed)[-3:]] == [
        ("OPA", "call", "ok"),
        ("Gateway", "authorize get_transactions", "ok"),
        ("Gateway", "forward get_transactions", "error"),
    ]
    rid = failed.headers["X-Request-Id"]
    assert any(entry.name.startswith("mcp_gateway") and f"request={rid}" in entry.getMessage()
               and "operation=forward result=error" in entry.getMessage() for entry in caplog.records)


async def test_bank_rejection_is_not_a_technical_failure(chat, customers):
    customers.overrides["/bank/transactions"] = JSONResponse({"code": "invalid_input"}, status_code=422)
    async with chat() as client:
        response = await query(client)
    assert response.status_code == 422 and response.json() == {"code": "invalid_input"}
    assert [(c, op, result) for c, op, _, result in steps(response)[-2:]] == [
        ("Bank", "read", "denied"), ("Server", "execute get_transactions", "denied"),
    ]
