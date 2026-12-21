from typing import Annotated, Literal

from pydantic import BeforeValidator, Field

from mcp_server.settings import Endpoint, NonBlank, Seconds, _reject_boolean, _Section


class OllamaSettings(_Section):
    base_url: Endpoint
    model: NonBlank


class FoundrySettings(_Section):
    endpoint: Endpoint
    deployment: NonBlank


class LlmSettings(_Section):
    provider: Literal["mock", "ollama", "foundry"]
    mock_url: Endpoint | None = None
    temperature: Annotated[float, Field(ge=0, allow_inf_nan=False), BeforeValidator(_reject_boolean)]
    timeout_seconds: Seconds
    ollama: OllamaSettings | None = None
    foundry: FoundrySettings | None = None
