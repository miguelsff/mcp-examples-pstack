import json
from unittest.mock import AsyncMock

import httpx
import pytest

from mcp_host.features.duplicate_charge.agent import ModelAgent, Stage, build_agent
from mcp_host.settings import LlmSettings
from mcp_host.shared.errors import Failure


@pytest.mark.asyncio
@pytest.mark.parametrize("output", [
    {"action": "verify_payment"},
    {"action": "create_claim"},
    {"action": "reverse_transaction"},
    {"action": "notify_customer"},
    {"action": "get_transactions", "amount": "899.00"},
    {"action": "get_transactions", "arguments": {"approved": True}},
    {"action": True},
    "raw response",
])
async def test_proposal_cannot_skip_a_stage_add_arguments_or_order_a_write(output):
    provider = AsyncMock()
    provider.propose.return_value = output
    with pytest.raises(Failure, match="upstream_unavailable"):
        await ModelAgent(provider).propose(Stage.START)
    with pytest.raises(Failure, match="forbidden"):
        await ModelAgent(provider).propose("user-controlled")
    provider.propose.assert_awaited_once()


@pytest.mark.asyncio
async def test_ollama_receives_only_read_stages_and_no_inherited_credentials():
    requests = []

    def respond(request):
        requests.append(request)
        data = json.loads(request.content)
        options = json.loads(data["messages"][1]["content"])
        content = json.dumps({"action": options["choices"][0]})
        return httpx.Response(200, json={"message": {"content": content}})

    settings = LlmSettings(
        provider="ollama", temperature=0.0,
        ollama={"base_url": "http://127.0.0.1:11434", "model": "local"},
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond),
        headers={"Authorization": "Bearer private", "X-Service-Authorization": "private"},
        cookies={"session": "private"}, auth=("advisor", "private"),
    ) as http:
        agent = build_agent(settings, http)
        assert await agent.scenarios() is None
        for stage in Stage:
            assert await agent.propose(stage) == stage.value[0]
    assert len(requests) == 4
    for request in requests:
        assert request.url.path == "/api/chat"
        assert not {"authorization", "x-service-authorization", "cookie"} & request.headers.keys()
        assert b"private" not in request.content


@pytest.mark.asyncio
async def test_ollama_rejects_invalid_content_and_foundry_is_disconnected():
    async with httpx.AsyncClient(transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json={"message": {"content": "private"}})
    )) as http:
        settings = LlmSettings(
            provider="ollama", temperature=0,
            ollama={"base_url": "http://127.0.0.1:11434", "model": "local"},
        )
        with pytest.raises(Failure, match="^upstream_unavailable$"):
            await build_agent(settings, http).propose(Stage.START)
        with pytest.raises(ValueError, match="no disponible"):
            build_agent(LlmSettings(provider="foundry", temperature=0), http)
        mock = LlmSettings(provider="mock", temperature=0, mock_url="http://127.0.0.1:8300/foundry")
        agent = build_agent(mock, http)
        with pytest.raises(Failure, match="^upstream_unavailable$"):
            await agent.scenarios()


@pytest.mark.asyncio
async def test_scenario_outage_cannot_trigger_automatic_model_selection():
    calls = []

    def outage(request):
        calls.append((request.method, str(request.url)))
        raise httpx.ReadTimeout("PRIVATE")

    settings = LlmSettings(
        provider="mock", temperature=0, mock_url="http://127.0.0.1:8300/foundry",
        ollama={"base_url": "http://127.0.0.1:11434", "model": "local"},
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(outage)) as http:
        agent = build_agent(settings, http)
        with pytest.raises(Failure, match="^upstream_unavailable$"):
            await agent.scenarios()
        with pytest.raises(Failure, match="forbidden"):
            await agent.propose(Stage.START)
        assert await agent.propose(Stage.PAIR_SELECTED) == "verify_payment"
        assert await agent.propose(Stage.PAYMENT_CHECKED) == "summarize_case"
    assert calls == [("GET", "http://127.0.0.1:8300/foundry/scenarios")]
