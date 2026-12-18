"""Composition root: construye el cliente concreto a partir de Settings."""

from __future__ import annotations

from agent_framework import MCPStreamableHTTPTool

from mcp_client.infrastructure.config.settings import Settings
from mcp_client.infrastructure.mcp.agent_tools_client import AgentFrameworkToolsClient


def build_tools_client(settings: Settings | None = None) -> AgentFrameworkToolsClient:
    """Crea el adapter MCP conectado al servidor configurado en `settings`."""
    settings = settings or Settings()
    tool = MCPStreamableHTTPTool(name=settings.server_name, url=settings.server_url)
    return AgentFrameworkToolsClient(tool)
