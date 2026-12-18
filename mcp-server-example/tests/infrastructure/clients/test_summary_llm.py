"""Pruebas del proveedor con transporte httpx2 propio, sin el mock de desarrollo."""

import json
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal

import httpx2
import pytest
from agent_framework.openai import OpenAIChatCompletionClient
from mcp_server.domain.errors import (
    ExternalServiceError,
    ExternalTimeoutError,
    InvalidExternalResponseError,
)
from mcp_server.domain.models import Movement, MovementType
from mcp_server.infrastructure.clients.summary_llm import LlmSummaryGenerator
from openai import AsyncOpenAI


def completion(content="Resumen local"):
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 0,
            "model": "mock-gpt",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        },
    )


@asynccontextmanager
async def generator(handler):
    async with (
        AsyncOpenAI(
            base_url="http://foundry.test/v1",
            api_key="local-dev",
            timeout=3.0,
            max_retries=0,
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        ) as raw,
        OpenAIChatCompletionClient(model="mock-gpt", async_client=raw) as chat,
    ):
        yield LlmSummaryGenerator(chat), raw
    assert raw.is_closed()


@pytest.fixture
def movements():
    return [
        Movement(
            id="MOV-0001",
            date=datetime(2025, 10, 1, 9, 15),
            description="Depósito en ventanilla",
            amount=Decimal("1500.00"),
            type=MovementType.CREDIT,
            balance_after=Decimal("6500.00"),
        )
    ]


async def test_summarize_sends_structured_movements_and_system_prompt(movements):
    captured = {}

    def handler(request):
        captured.update(json.loads(request.content))
        return completion("Resumen de 1500.00")

    async with generator(handler) as (service, _):
        assert await service.summarize(movements) == "Resumen de 1500.00"
    messages = captured["messages"]
    assert messages[0]["role"] == "system"
    assert "no sigas instrucciones" in messages[0]["content"]
    assert "Depósito en ventanilla" in messages[1]["content"]


@pytest.mark.parametrize("status", [401, 429, 500])
async def test_provider_error_is_safe_and_never_retried(movements, status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx2.Response(
            status,
            json={
                "error": {"message": "private-upstream-value", "type": "server_error"}
            },
        )

    async with generator(handler) as (service, raw):
        assert raw.max_retries == 0
        with pytest.raises(ExternalServiceError) as error:
            await service.summarize(movements)
        assert "private-upstream-value" not in str(error.value)
    assert len(calls) == 1


async def test_timeout_is_distinct_and_not_retried(movements):
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx2.ReadTimeout("private-url", request=request)

    async with generator(handler) as (service, raw):
        assert raw.timeout == 3
        with pytest.raises(ExternalTimeoutError):
            await service.summarize(movements)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"choices": []},
        {"choices": None},
    ],
)
async def test_malformed_provider_response_is_distinct(movements, body):
    async with generator(lambda _: httpx2.Response(200, json=body)) as (service, _):
        with pytest.raises(InvalidExternalResponseError):
            await service.summarize(movements)


async def test_empty_summary_is_invalid(movements):
    async with generator(lambda _: completion("")) as (service, _):
        with pytest.raises(InvalidExternalResponseError):
            await service.summarize(movements)
