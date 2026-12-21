import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn
from fastmcp import FastMCP
from starlette.middleware import Middleware

from .features.create_claim.tool import create_claim
from .features.detect_duplicates.tool import detect_duplicates
from .features.get_transactions.tool import get_transactions
from .features.notify_customer.tool import notify_customer
from .features.reverse_transaction.tool import reverse_transaction
from .features.summarize_case.tool import summarize_case
from .features.verify_payment.tool import verify_payment
from .settings import Settings, load_settings
from .shared.llm.factory import select_provider
from .shared.security.identity import Credentials
from .shared.security.transport import GatewayGuard


def create_app(settings: Settings | None = None, *, transport: httpx.AsyncBaseTransport | None = None):
    settings = settings or load_settings()
    credentials = Credentials.load()
    http = httpx.AsyncClient(
        transport=transport, timeout=settings.clients.timeout_seconds, trust_env=False,
    )
    prompt = Path(__file__).parent / "features/summarize_case/prompt.md"
    provider = select_provider(settings.llm, http, prompt.read_text(encoding="utf-8"))
    tools = [
        get_transactions, detect_duplicates, verify_payment, summarize_case,
        create_claim, reverse_transaction, notify_customer,
    ]

    @asynccontextmanager
    async def lifespan(server):
        async with http:
            yield

    server = FastMCP(
        "Fraude", tools=tools, lifespan=lifespan, mask_error_details=True,
        dereference_schemas=False,
    )
    guard = Middleware(
        GatewayGuard, settings=settings, credentials=credentials, tools=tools, http=http, llm=provider,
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
