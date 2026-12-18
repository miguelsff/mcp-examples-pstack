"""Configuración de conexión; no depende del servidor ni de sus paquetes."""

from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator, Field, HttpUrl, TypeAdapter
from pydantic_settings import BaseSettings, SettingsConfigDict


def _url(value: str) -> str:
    parsed = TypeAdapter(HttpUrl).validate_python(value)
    if parsed.username or parsed.password or parsed.fragment:
        raise ValueError("URL MCP inválida")
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MCP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )
    server_url: Annotated[str, AfterValidator(_url)] = "http://127.0.0.1:8000/mcp"
    server_name: str = Field("mcp-server-example", min_length=1)
    demo_customer_id: str = Field("CUST-0001", min_length=1)
