import httpx

from mcp_host.settings import LlmSettings
from mcp_host.shared.llm.client import LLMClient
from mcp_host.shared.llm.providers.foundry_client import FoundryClient, service_token
from mcp_host.shared.llm.providers.mock_client import MockClient
from mcp_host.shared.llm.providers.ollama_client import OllamaClient


def select_provider(settings: LlmSettings, http: httpx.AsyncClient) -> LLMClient | MockClient:
    if settings.provider == "mock" and settings.mock_url:
        return MockClient(http, str(settings.mock_url), settings.timeout_seconds)
    if settings.provider == "ollama" and settings.ollama:
        return OllamaClient(settings.ollama, http, settings.temperature, settings.timeout_seconds)
    if settings.provider == "foundry" and settings.foundry:
        return FoundryClient(
            settings.foundry, http, settings.timeout_seconds, service_token(settings.foundry),
        )
    raise ValueError("Proveedor no disponible en la demo sin conexión")
