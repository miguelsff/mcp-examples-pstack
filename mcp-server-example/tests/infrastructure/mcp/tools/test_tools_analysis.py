"""Tests de la tool MCP de resumen de movimientos (MCPServer in-process vía mcp.Client)."""

from __future__ import annotations

from typing import Any

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp_server.infrastructure.bootstrap import Container
from mcp_server.infrastructure.mcp.server import create_server


@pytest.fixture
def server(accounts_api, cards_api, summary_generator) -> MCPServer:
    return create_server(
        container=Container(accounts_api, cards_api, summary_generator)
    )


async def test_registers_the_summarize_transactions_tool(server: MCPServer) -> None:
    async with Client(server) as client:
        tools = await client.list_tools()

    assert {tool.name for tool in tools.tools} >= {"summarize_transactions"}


async def test_summarize_transactions_returns_generator_response(
    server: MCPServer, summary_generator: Any
) -> None:
    movements = [
        {
            "id": "MOV-0001",
            "date": "2025-10-01T09:15:00",
            "description": "Depósito en ventanilla",
            "amount": "100.00",
            "type": "credito",
            "balance_after": "100.00",
        }
    ]

    async with Client(server) as client:
        result = await client.call_tool(
            "summarize_transactions", {"movements": movements}
        )

    assert not result.is_error
    assert result.structured_content == {"result": summary_generator.response}
    assert len(summary_generator.calls) == 1
    assert summary_generator.calls[0][0].id == "MOV-0001"


async def test_summarize_transactions_empty_list_returns_no_movements_message(
    server: MCPServer,
) -> None:
    async with Client(server) as client:
        result = await client.call_tool("summarize_transactions", {"movements": []})

    assert not result.is_error
    assert result.structured_content == {
        "result": "No hay movimientos en el periodo consultado."
    }
