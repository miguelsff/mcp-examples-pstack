"""Configuración de la aplicación leída desde variables de entorno (prefijo MCP_)."""

from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator, Field, HttpUrl, SecretStr, TypeAdapter
from pydantic_settings import BaseSettings, SettingsConfigDict


def _http_url(value: str) -> str:
    parsed = TypeAdapter(HttpUrl).validate_python(value)
    if parsed.username or parsed.password:
        raise ValueError("usar credenciales separadas de la URL")
    return value


HttpEndpoint = Annotated[str, AfterValidator(_http_url)]


class Settings(BaseSettings):
    """Parámetros de configuración del servidor MCP y sus adaptadores."""

    model_config = SettingsConfigDict(
        env_prefix="MCP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    accounts_api_base_url: HttpEndpoint = "http://127.0.0.1:8001"
    cards_api_base_url: HttpEndpoint = "http://127.0.0.1:8002"
    llm_base_url: HttpEndpoint = "http://127.0.0.1:8003/v1"
    llm_api_key: SecretStr = SecretStr("local-dev")
    llm_model: str = Field("mock-gpt", min_length=1)
    http_timeout_seconds: float = Field(10.0, gt=0, allow_inf_nan=False)
    llm_timeout_seconds: float = Field(30.0, gt=0, allow_inf_nan=False)

    server_name: str = Field("mcp-server-example", min_length=1)
    host: str = Field("127.0.0.1", min_length=1)
    port: int = Field(8000, ge=1, le=65535)
