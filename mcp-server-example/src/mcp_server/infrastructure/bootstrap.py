"""Composition root: crea recursos dentro del lifespan y limpia arranques parciales."""

from __future__ import annotations

from contextlib import AsyncExitStack
from dataclasses import dataclass, field

from agent_framework.openai import OpenAIChatCompletionClient
from mcp_server.domain.ports import AccountsApiPort, CardsApiPort, SummaryGeneratorPort
from mcp_server.infrastructure.clients.accounts_api import HttpAccountsApi
from mcp_server.infrastructure.clients.cards_api import HttpCardsApi
from mcp_server.infrastructure.clients.summary_llm import LlmSummaryGenerator
from mcp_server.infrastructure.config.settings import Settings
from openai import AsyncOpenAI


@dataclass
class Container:
    """Puertos y recursos propios. Un contenedor inyectado pertenece al llamador."""

    accounts_api: AccountsApiPort
    cards_api: CardsApiPort
    summary_generator: SummaryGeneratorPort
    _resources: AsyncExitStack = field(default_factory=AsyncExitStack, repr=False)

    async def aclose(self) -> None:
        """Intenta todos los cierres, incluso si alguno falla; es repetible."""
        await self._resources.aclose()


async def build_container(settings: Settings | None = None) -> Container:
    """Construye los clientes; cierra los ya creados si falla otro constructor."""
    settings = settings if settings is not None else Settings()
    resources = AsyncExitStack()
    try:
        accounts = HttpAccountsApi(
            settings.accounts_api_base_url, timeout=settings.http_timeout_seconds
        )
        resources.push_async_callback(accounts.aclose)
        cards = HttpCardsApi(
            settings.cards_api_base_url, timeout=settings.http_timeout_seconds
        )
        resources.push_async_callback(cards.aclose)
        llm = await resources.enter_async_context(
            AsyncOpenAI(
                api_key=settings.llm_api_key.get_secret_value(),
                base_url=settings.llm_base_url,
                timeout=settings.llm_timeout_seconds,
                max_retries=0,
            )
        )
        chat = await resources.enter_async_context(
            OpenAIChatCompletionClient(
                model=settings.llm_model,
                async_client=llm,
            )
        )
        return Container(accounts, cards, LlmSummaryGenerator(chat), resources)
    except BaseException:
        await resources.aclose()
        raise
