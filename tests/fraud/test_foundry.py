"""Cambiar solo los YAML y observar las dos interfaces HTTP del modelo."""
import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from fastapi.responses import JSONResponse, RedirectResponse

from customer_stack import chat_session, customer_services, serve
from foundry_destination import READS, configure, destination as destination
from mcp_host.settings import load_settings as load_host
from mcp_server.server import create_app
from mcp_server.settings import load_settings as load_server

pytestmark = pytest.mark.asyncio
MESSAGES = "/api/chat/messages"
START = {"text": "Me cobraron dos veces"}


@pytest.mark.parametrize("component,load", [("host", load_host), ("server", load_server)])
async def test_both_components_reject_a_zero_port_before_calling_foundry(component, load, monkeypatch, tmp_path):
    configure(tmp_path, component, "http://127.0.0.1:0")
    monkeypatch.setenv("APP_PROFILE", "local")
    monkeypatch.setenv(f"{component.upper()}_CONFIG_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="endpoint"):
        load()


@pytest.fixture
def models(tmp_path, monkeypatch, destination):
    endpoint, requests, responses = destination

    @asynccontextmanager
    async def run(*, host=False, server=False, failure=None, timeout=None):
        if failure:
            responses.append(failure)
        async with customer_services(tmp_path, monkeypatch) as (services, reservation):
            monkeypatch.setenv("APP_PROFILE", "local")
            configure(tmp_path / "server", "server", endpoint, enabled=server, timeout=timeout)
            configure(tmp_path / "host", "host", endpoint, enabled=host, timeout=timeout)
            monkeypatch.setenv("SERVER_CONFIG_DIR", str(tmp_path / "server"))
            async with serve(create_app(), reservation):
                async with chat_session(services, monkeypatch, tmp_path / "host") as chat:
                    yield chat, services, requests

    return run


async def test_only_server_switches_to_second_destination(models):
    async with models(server=True) as (chat, services, requests):
        async with chat() as client:
            response = await client.post(MESSAGES, json=START)
        assert response.status_code == 200
        message = response.json()["message"]
        assert "una sola compra" in message.lower() and "899.00" in message
        assert "Foundry" in message and "simulado" not in message
        assert services.foundry_requests == [("GET", "", 0)]
        assert not services.summary_requests
        summary, = requests
        assert summary["model"] == "server-deployment"
        prompt, choices = summary["messages"]
        assert prompt["role"] == "system" and "{importe}" in prompt["content"]
        assert choices["role"] == "user" and choices["content"].count("{importe}") == 2
        for private in ("MOV-", "VER-", "CARD-", "CUS-", "MER-", "Electro", "899", "2025", "4521"):
            assert private not in str(summary)


async def test_only_host_switches_and_selection_stays_local(models):
    async with models(host=True) as (chat, services, requests):
        async with chat("cliente-b") as client:
            assert (await client.get("/api/chat/examples")).json() == {"messages": []}
            initial = (await client.post(MESSAGES, json=START)).json()
            assert "importe" in initial["message"]
            assert services.calls == ["get_transactions", "detect_duplicates"]
            assert len(requests) == 2 and not services.payment_pairs
            result = await client.post(MESSAGES, json={
                "conversation_id": initial["conversation_id"], "text": "S/ 35",
            })
        assert result.status_code == 200
        answer = result.json()
        assert "distintas" in answer["message"] and "Foundry simulado" in answer["message"]
        assert "proposal_id" not in answer
        assert services.calls == list(READS.values())
        assert not services.foundry_requests and len(services.summary_requests) == 1
        steps = json.loads(result.headers["X-Trace-Steps"])
        assert [step[3] for step in steps if step[:2] == ["Foundry", "proposal"]] == ["ok", "ok"]
        for request, (stage, action) in zip(requests, READS.items(), strict=True):
            assert request["model"] == "host-deployment"
            assert request["response_format"] == {"type": "json_object"}
            prompt, options = request["messages"]
            assert prompt["role"] == "system" and "JSON" in prompt["content"]
            assert options["role"] == "user"
            assert json.loads(options["content"]) == {"stage": stage, "choices": [action]}


def invalid_reply(component, fault):
    if fault == "unavailable":
        return JSONResponse({"error": "private"}, status_code=503)
    if fault == "redirect":
        return RedirectResponse("/openai/v1/chat/completions")
    content = ('{"action":"get_transactions"}' if component == "host"
               else "Una sola compra generó dos cargos de {importe}.")
    if fault == "write":
        content = '{"action":"create_claim"}' if component == "host" else "Registramos el reclamo."
    reply = DelayedResponse if fault == "timeout" else JSONResponse
    return reply({"choices": [{
        "finish_reason": "length" if fault == "truncated" else "stop",
        "message": {"role": "assistant", "content": content},
    }]})


class DelayedResponse(JSONResponse):
    async def __call__(self, scope, receive, send):
        await asyncio.sleep(.5)
        await super().__call__(scope, receive, send)


@pytest.mark.parametrize("component", ["server", "host"])
@pytest.mark.parametrize("fault", ["truncated", "write", "unavailable", "redirect", "timeout"])
async def test_failed_call_stops_without_another_attempt_or_provider(models, component, fault):
    failure = invalid_reply(component, fault)
    timeout = .1 if fault == "timeout" else None
    async with models(**{component: True}, failure=failure, timeout=timeout) as (chat, services, requests):
        async with chat() as client:
            response = await client.post(MESSAGES, json=START)
        assert response.status_code == 503
        assert response.json() == {"code": "upstream_unavailable"}
        assert len(requests) == 1
        assert not services.summary_requests
        assert len(services.foundry_requests) == (1 if component == "server" else 0)
        assert services.calls == (list(READS.values()) if component == "server" else [])
        if component == "host":
            step = json.loads(response.headers["X-Trace-Steps"])[-1]
            expected = ["Host", "upstream_unavailable"] if fault == "write" else ["Foundry", "proposal"]
            assert step[:2] == expected and step[3] == "error"
        if fault == "unavailable":
            async with chat() as client:
                recovered = await client.post(MESSAGES, json=START)
                assert recovered.status_code == 200
                assert recovered.json()["proposal_id"]
            assert len(requests) == (2 if component == "server" else 5)


@pytest.mark.parametrize("path", ["/foundry/scenarios", "/foundry/summary"])
async def test_simulator_outage_never_uses_an_available_second_destination(models, path):
    async with models() as (chat, services, requests):
        services.overrides[path] = JSONResponse({"error": "private"}, status_code=503)
        async with chat() as client:
            response = await client.post(MESSAGES, json=START)
        assert response.status_code == 503
        assert response.json() == {"code": "upstream_unavailable"}
        assert [route for route, _ in services.received].count(path) == 1
        assert not requests


async def test_simulator_uses_the_host_model_timeout(models):
    async with models(timeout=.1) as (chat, services, requests):
        services.delay["/foundry/scenarios"] = .5
        async with chat() as client:
            response = await client.post(MESSAGES, json=START)
        assert response.status_code == 503
        assert len(services.foundry_requests) == 1
        assert not requests and not services.calls
