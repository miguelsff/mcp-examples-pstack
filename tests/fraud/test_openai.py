"""OpenAI en memoria; solo los servicios de la demo usan sockets de loopback."""
import json

import httpx
import pytest

from customer_stack import chat_session, customer_services, serve
from mcp_server.server import create_app


def completion(content):
    return httpx.Response(200, json={"choices": [{
        "finish_reason": "stop", "message": {"role": "assistant", "content": content},
    }]})


@pytest.mark.asyncio
async def test_openai_summary_keeps_chat_simulated_and_amount_local(tmp_path, monkeypatch):
    requests = []
    async with (
        customer_services(tmp_path, monkeypatch) as (services, reservation),
        httpx.AsyncClient(trust_env=False) as local,
    ):
        monkeypatch.setenv("APP_PROFILE", "connected")
        monkeypatch.setenv("SERVER_LLM__PROVIDER", "openai")
        monkeypatch.setenv("SERVER_SECURITY__ALLOWED_HOSTS", '["api.openai.com"]')
        monkeypatch.setenv("OPENAI_API_KEY", "test-only-summary")

        async def respond(request):
            if request.url.host == "127.0.0.1":
                assert "test-only-summary" not in str(request.headers.raw)
                return await local.send(request)
            requests.append(request)
            return completion("Una sola compra generó dos cargos de {importe}.")

        async with serve(create_app(transport=httpx.MockTransport(respond)), reservation):
            # En la demo real el Host y OPA se ejecutan en procesos independientes.
            monkeypatch.setenv("APP_PROFILE", "test")
            async with chat_session(services, monkeypatch) as chat, chat() as client:
                response = await client.post("/api/chat/messages", json={"text": "Me cobraron dos veces"})

    assert response.status_code == 200
    message = response.json()["message"]
    assert "Una sola compra generó dos cargos de S/ 899.00." in message
    assert "Origen del resumen: OpenAI." in message
    assert services.foundry_requests == [("GET", "", 0)] and not services.summary_requests
    assert "create_claim" not in services.calls
    steps = json.loads(response.headers["X-Trace-Steps"])
    assert any(step[:2] == ["OpenAI", "summary"] and step[3] == "ok" for step in steps)
    request, = requests
    assert request.method == "POST" and str(request.url) == "https://api.openai.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-only-summary"
    payload = json.loads(request.content)
    assert payload["model"] == "gpt-5.4-mini"
    assert payload["messages"][1]["content"].count("{importe}") == 2
    for private in ("899", "MOV-", "CARD-", "test-only-summary", "Me cobraron"):
        assert private not in str(payload)
