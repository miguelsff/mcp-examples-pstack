import httpx

from .client import LLMClient
from .providers.mock_client import MockClient
from .providers.ollama_client import OllamaClient
from .settings import LlmSettings


def select_provider(settings: LlmSettings, http: httpx.AsyncClient, prompt: str) -> LLMClient:
    if settings.provider == "mock" and settings.mock_url:
        return MockClient(http, str(settings.mock_url), settings.timeout_seconds, prompt)
    if settings.provider == "ollama" and settings.ollama:
        return OllamaClient(
            settings.ollama, http, settings.temperature, settings.timeout_seconds, prompt,
        )
    raise ValueError("Foundry requiere un adaptador configurado fuera de la demo")
