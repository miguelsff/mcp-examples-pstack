import httpx

from .client import LLMClient
from .settings import LlmSettings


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
        from .providers.foundry_client import FoundryClient, service_token

        return FoundryClient(
            settings.foundry, http, settings.timeout_seconds, prompt, service_token(settings.foundry),
        )
    raise ValueError("llm.provider no disponible")
