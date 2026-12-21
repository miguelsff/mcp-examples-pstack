import httpx

from .client import LLMClient
from .providers.ollama_client import OllamaClient
from .settings import LlmSettings


def select_provider(settings: LlmSettings, http: httpx.AsyncClient, prompt: str) -> LLMClient:
    if settings.provider == "mock":
        try:
            from .providers.mock_client import MockClient
        except ModuleNotFoundError:
            raise ValueError("summarize_case: llm.provider=mock solo está disponible en desarrollo") from None

        return MockClient()
    if settings.provider == "ollama" and settings.ollama:
        return OllamaClient(
            settings.ollama, http, settings.temperature, settings.timeout_seconds, prompt,
        )
    raise ValueError("Foundry requiere un adaptador configurado fuera de la demo")
