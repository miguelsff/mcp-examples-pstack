import httpx

from mcp_server.features.settings import LlmSettings

from .client import LLMClient
from .providers.mock_client import MockClient
from .providers.ollama_client import OllamaClient


def select_provider(settings: LlmSettings, http: httpx.AsyncClient, prompt: str) -> LLMClient:
    if settings.provider == "mock":
        return MockClient()
    if settings.provider == "ollama" and settings.ollama:
        return OllamaClient(
            settings.ollama, http, settings.temperature, settings.timeout_seconds, prompt,
        )
    raise ValueError("Foundry requiere un adaptador configurado fuera de la demo")
