import logging
import os
from contextlib import asynccontextmanager

import httpx
import uvicorn
from fastmcp import FastMCP
from starlette.middleware import Middleware

from .adapters.fastmcp_adapter import adapt
from .registry import Settings, build_catalog, load_credentials
from .settings import load_settings
from .shared.security.transport import GatewayGuard


def create_app(settings: Settings | None = None, *, transport: httpx.AsyncBaseTransport | None = None):
    settings = settings or load_settings()
    credentials = load_credentials()
    http = httpx.AsyncClient(
        transport=transport, timeout=settings.timeout_seconds, trust_env=False,
    )
    catalog = build_catalog(settings, http)
    tools = [adapt(tool, catalog.schema) for tool in catalog.tools]

    @asynccontextmanager
    async def lifespan(server):
        async with http:
            yield

    server = FastMCP(
        "MCP Server", tools=tools, lifespan=lifespan, mask_error_details=True,
        dereference_schemas=False,
    )
    guard = Middleware(
        GatewayGuard, settings=settings, credentials=credentials, catalog=catalog, http=http,
    )
    return server.http_app(
        path=settings.http.path, transport="streamable-http",
        json_response=True, stateless_http=False, middleware=[guard],
    )


def main():
    os.environ["OTEL_SDK_DISABLED"] = "true"
    os.environ["FASTMCP_CHECK_FOR_UPDATES"] = "off"
    settings = load_settings()
    logging.basicConfig(level=settings.logging.level)
    for name in ("httpx", "httpcore", "mcp", "fastmcp"):
        logging.getLogger(name).setLevel(logging.WARNING)
    uvicorn.run(create_app(settings), host=settings.http.host, port=settings.http.port, access_log=False)


if __name__ == "__main__":
    main()
