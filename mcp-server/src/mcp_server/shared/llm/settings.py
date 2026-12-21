from typing import Annotated, ClassVar, Literal

from pydantic import AfterValidator, BeforeValidator, Field, HttpUrl

from mcp_server.settings import Endpoint, NonBlank, Seconds, _reject_boolean, _Section


class OllamaSettings(_Section):
    base_url: Endpoint
    model: NonBlank


def _foundry_resource(url: HttpUrl) -> HttpUrl:
    if url.path not in ("/", "/openai/v1", "/openai/v1/"):
        raise ValueError("Expected the Azure resource URL or its /openai/v1/ base")
    return HttpUrl(str(url).rstrip("/").removesuffix("/openai/v1"))


class FoundrySettings(_Section):
    endpoint: Annotated[Endpoint, AfterValidator(_foundry_resource)]
    deployment: NonBlank


class OpenAISettings(_Section):
    endpoint: ClassVar[HttpUrl] = HttpUrl("https://api.openai.com/v1/chat/completions")
    model: NonBlank


class LlmSettings(_Section):
    provider: Literal["mock", "ollama", "foundry", "openai"]
    mock_url: Endpoint | None = None
    temperature: Annotated[float, Field(ge=0, allow_inf_nan=False), BeforeValidator(_reject_boolean)]
    timeout_seconds: Seconds
    ollama: OllamaSettings | None = None
    foundry: FoundrySettings | None = None
    openai: OpenAISettings | None = None
