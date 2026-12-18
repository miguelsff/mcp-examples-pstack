"""Factory MCP: registrar metadatos no construye conexiones ni singletons."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, InputRequiredResult
from mcp_server.infrastructure.bootstrap import Container, build_container
from mcp_server.infrastructure.config.settings import Settings
from mcp_server.infrastructure.mcp.errors import classify_error, error_result
from mcp_server.infrastructure.mcp.tools.accounts import register_accounts_tools
from mcp_server.infrastructure.mcp.tools.analysis import register_analysis_tools
from mcp_server.infrastructure.mcp.tools.cards import register_cards_tools

log = logging.getLogger(__name__)


class BankMCPServer(MCPServer[Container]):
    """Adapta errores del método público; el SDK sigue gestionando el protocolo."""

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Context[Container, Any] | None = None,
    ) -> CallToolResult | InputRequiredResult:
        if name not in {tool.name for tool in await self.list_tools()}:
            return error_result("NOT_FOUND")
        try:
            return await super().call_tool(name, arguments, context)
        except Exception as error:  # noqa: BLE001 - frontera pública; no serializar fallos internos
            code = classify_error(error)
            # No imprimir argumentos, nombre recibido, causa ni traceback.
            log.warning("MCP tool failed code=%s", code)
            return error_result(code)


def create_server(
    settings: Settings | None = None,
    *,
    container: Container | None = None,
) -> BankMCPServer:
    """Cada llamada devuelve un servidor nuevo; el llamador conserva lo inyectado."""
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(_server: MCPServer[Container]) -> AsyncIterator[Container]:
        resources = (
            container if container is not None else await build_container(config)
        )
        try:
            yield resources
        finally:
            if container is None:
                await resources.aclose()

    server = BankMCPServer(
        name=config.server_name,
        instructions="Servidor MCP de ejemplo para consultar cuentas, tarjetas y generar resúmenes.",
        lifespan=lifespan,
    )
    register_accounts_tools(server)
    register_cards_tools(server)
    register_analysis_tools(server)
    return server
