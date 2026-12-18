"""Arranca el servidor instalado. Ejecutar desde mcp-server-example."""

import logging

from mcp_server.infrastructure.config.settings import Settings
from mcp_server.infrastructure.mcp.server import create_server


def main() -> None:
    # Los clientes HTTP no deben registrar URLs con identificadores bancarios.
    for name in ("httpx", "httpx2", "openai", "agent_framework"):
        logging.getLogger(name).setLevel(logging.WARNING)
    settings = Settings()
    create_server(settings).run(
        transport="streamable-http",
        host=settings.host,
        port=settings.port,
        streamable_http_path="/mcp",
    )


if __name__ == "__main__":
    main()
