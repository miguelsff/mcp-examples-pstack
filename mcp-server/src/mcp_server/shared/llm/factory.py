import httpx

from .client import LLMClient
from .providers.foundry_client import FoundryClient, service_token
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
    if settings.provider == "foundry" and settings.foundry:
        return FoundryClient(
            settings.foundry, http, settings.timeout_seconds, prompt, service_token(settings.foundry),
        )
    raise ValueError("summarize_case: llm.provider no disponible")
