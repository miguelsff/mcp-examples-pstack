import httpx

from mcp_host.settings import LlmSettings
from mcp_host.shared.llm.client import LLMClient
from mcp_host.shared.llm.providers.chat_completions import ChatCompletionsClient, foundry_token, openai_key
from mcp_host.shared.llm.providers.mock_client import MockClient
from mcp_host.shared.llm.providers.ollama_client import OllamaClient


def select_provider(settings: LlmSettings, http: httpx.AsyncClient) -> LLMClient | MockClient:
    if settings.provider == "mock" and settings.mock_url:
        return MockClient(http, str(settings.mock_url), settings.timeout_seconds)
    if settings.provider == "ollama" and settings.ollama:
        return OllamaClient(settings.ollama, http, settings.temperature, settings.timeout_seconds)
    if settings.provider == "foundry" and settings.foundry:
        return ChatCompletionsClient(
            component="Foundry", url=str(settings.foundry.endpoint).rstrip("/") + "/openai/v1/chat/completions",
            model=settings.foundry.deployment, token=foundry_token(settings.foundry),
            http=http, timeout=settings.timeout_seconds,
        )
    if settings.provider == "openai" and settings.openai:
        return ChatCompletionsClient(
            component="OpenAI", url=str(settings.openai.endpoint), model=settings.openai.model, token=openai_key(),
            http=http, timeout=settings.timeout_seconds,
        )
    raise ValueError("Proveedor no disponible en la demo sin conexión")
