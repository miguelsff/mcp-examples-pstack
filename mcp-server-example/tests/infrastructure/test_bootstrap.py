"""Tests del composition root (Container / build_container)."""

from __future__ import annotations

import pytest
from mcp_server.infrastructure.bootstrap import build_container
from mcp_server.infrastructure.clients.accounts_api import HttpAccountsApi
from mcp_server.infrastructure.clients.cards_api import HttpCardsApi
from mcp_server.infrastructure.clients.summary_llm import LlmSummaryGenerator
from mcp_server.infrastructure.config.settings import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        accounts_api_base_url="http://accounts.local",
        cards_api_base_url="http://cards.local",
        llm_base_url="http://foundry.local/v1",
        llm_api_key="test-key",
        llm_model="test-model",
    )


async def test_build_container_wires_the_three_adapters(settings: Settings) -> None:
    container = await build_container(settings)

    assert isinstance(container.accounts_api, HttpAccountsApi)
    assert isinstance(container.cards_api, HttpCardsApi)
    assert isinstance(container.summary_generator, LlmSummaryGenerator)

    await container.aclose()


async def test_build_container_uses_the_configured_base_urls(
    settings: Settings,
) -> None:
    container = await build_container(settings)

    assert str(container.accounts_api._client.base_url) == "http://accounts.local"
    assert str(container.cards_api._client.base_url) == "http://cards.local"

    await container.aclose()


async def test_build_container_uses_default_settings_when_none_given() -> None:
    container = await build_container()

    assert (
        str(container.accounts_api._client.base_url) == Settings().accounts_api_base_url
    )

    await container.aclose()


async def test_real_owned_http_and_openai_resources_are_closed(settings):
    container = await build_container(settings)
    accounts = container.accounts_api._client
    cards = container.cards_api._client
    raw = container.summary_generator._client.client
    assert raw.timeout == settings.llm_timeout_seconds
    assert raw.max_retries == 0
    assert not accounts.is_closed and not cards.is_closed and not raw.is_closed()
    await container.aclose()
    assert accounts.is_closed and cards.is_closed and raw.is_closed()
