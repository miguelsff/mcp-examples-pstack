"""Transporte TCP real del SDK contra puertos fake; separado del contrato en memoria."""

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import uvicorn
from mcp import Client
from mcp_server.domain.models import Balance
from mcp_server.infrastructure.bootstrap import Container
from mcp_server.infrastructure.mcp.server import create_server

pytestmark = pytest.mark.integration


async def test_streamable_http_roundtrip_and_error():
    accounts = SimpleNamespace(
        get_balance=AsyncMock(
            return_value=Balance(
                available=Decimal("10.00"),
                current=Decimal("10.00"),
                currency="PEN",
            )
        )
    )
    server = create_server(
        container=Container(accounts, SimpleNamespace(), SimpleNamespace())
    )
    app = server.streamable_http_app(stateless_http=True)
    http = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=0,
            loop="asyncio",
            log_level="error",
            access_log=False,
        )
    )
    task = asyncio.create_task(http.serve())
    try:
        async with asyncio.timeout(10):
            while not http.started:
                if task.done():
                    await task
                    raise AssertionError("el servidor terminó antes de iniciar")
                await asyncio.sleep(0.01)
        port = http.servers[0].sockets[0].getsockname()[1]
        async with asyncio.timeout(10):
            async with Client(f"http://127.0.0.1:{port}/mcp") as client:
                tools = await client.list_tools()
                assert len(tools.tools) == 7
                result = await client.call_tool(
                    "get_account_balance", {"account_id": "ACC-0001"}
                )
                assert result.structured_content == {
                    "available": "10.00",
                    "current": "10.00",
                    "currency": "PEN",
                }
                error = await client.call_tool(
                    "calculate_installment", {"capital": "NaN", "tasa": "0", "plazo": 1}
                )
                assert error.is_error
        accounts.get_balance.assert_awaited_once_with("ACC-0001")
    finally:
        http.should_exit = True
        try:
            async with asyncio.timeout(10):
                await task
        except TimeoutError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
