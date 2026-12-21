import httpx

from mcp_host.settings import LlmSettings
from mcp_host.shared.llm.client import LLMClient
from mcp_host.shared.llm.providers.mock_client import MockClient
from mcp_host.shared.llm.providers.ollama_client import OllamaClient


def select_provider(settings: LlmSettings, http: httpx.AsyncClient) -> LLMClient:
    if settings.provider == "mock":
        return MockClient()
    if settings.provider == "ollama" and settings.ollama:
        return OllamaClient(settings.ollama, http, settings.temperature)
    raise ValueError("Proveedor no disponible en la demo sin conexión")
