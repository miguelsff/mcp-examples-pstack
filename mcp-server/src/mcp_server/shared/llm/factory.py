import httpx

from mcp_server.settings import LlmSettings

from .client import LLMClient


def select_provider(settings: LlmSettings, http: httpx.AsyncClient, prompt: str) -> LLMClient:
    if settings.provider == "mock" and settings.mock_url:
        from .providers.mock_client import MockClient

        return MockClient(http, str(settings.mock_url), settings.timeout_seconds, prompt)
    if settings.provider == "ollama" and settings.ollama:
        from .providers.ollama_client import OllamaClient

        return OllamaClient(
            settings.ollama, http, settings.temperature, settings.timeout_seconds, prompt,
        )
    if settings.provider == "foundry" and settings.foundry:
        from .providers.chat_completions import ChatCompletionsClient, foundry_token

        return ChatCompletionsClient(
            source="foundry", url=str(settings.foundry.endpoint).rstrip("/") + "/openai/v1/chat/completions",
            model=settings.foundry.deployment, token=foundry_token(settings.foundry),
            http=http, timeout=settings.timeout_seconds, prompt=prompt,
        )
    if settings.provider == "openai" and settings.openai:
        from .providers.chat_completions import ChatCompletionsClient, openai_key

        return ChatCompletionsClient(
            source="openai", url=str(settings.openai.endpoint), model=settings.openai.model, token=openai_key(),
            http=http, timeout=settings.timeout_seconds, prompt=prompt,
        )
    raise ValueError("llm.provider no disponible")
