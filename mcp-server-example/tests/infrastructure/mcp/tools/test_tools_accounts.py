"""Tests de las tools MCP de cuentas (MCPServer in-process vía mcp.Client)."""

from __future__ import annotations

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp_server.domain.models import Account
from mcp_server.infrastructure.bootstrap import Container
from mcp_server.infrastructure.mcp.server import create_server


@pytest.fixture
def server(accounts_api, cards_api, summary_generator) -> MCPServer:
    return create_server(
        container=Container(accounts_api, cards_api, summary_generator)
    )


async def test_registers_the_three_account_tools(server: MCPServer) -> None:
    async with Client(server) as client:
        tools = await client.list_tools()

    assert {tool.name for tool in tools.tools} >= {
        "get_customer_accounts",
        "get_account_balance",
        "get_account_transactions",
    }


async def test_get_customer_accounts_returns_serialized_accounts(
    server: MCPServer, account: Account
) -> None:
    async with Client(server) as client:
        result = await client.call_tool(
            "get_customer_accounts", {"customer_id": "CUST-0001"}
        )

    assert not result.is_error
    assert result.structured_content == {
        "result": [
            {
                "id": account.id,
                "type": "ahorros",
                "currency": "PEN",
                "alias": "Cuenta Sueldo",
                "balance": {
                    "available": "100.00",
                    "current": "100.00",
                    "currency": "PEN",
                },
            }
        ]
    }


async def test_get_customer_accounts_unknown_customer_is_error(
    server: MCPServer,
) -> None:
    async with Client(server) as client:
        result = await client.call_tool(
            "get_customer_accounts", {"customer_id": "CUST-9999"}
        )

    assert result.is_error


async def test_get_account_balance_returns_serialized_balance(
    server: MCPServer, account: Account
) -> None:
    async with Client(server) as client:
        result = await client.call_tool(
            "get_account_balance", {"account_id": account.id}
        )

    assert not result.is_error
    assert result.structured_content == {
        "available": "100.00",
        "current": "100.00",
        "currency": "PEN",
    }


async def test_get_account_balance_unknown_account_is_error(server: MCPServer) -> None:
    async with Client(server) as client:
        result = await client.call_tool(
            "get_account_balance", {"account_id": "ACC-9999"}
        )

    assert result.is_error


async def test_get_account_transactions_returns_serialized_movements(
    server: MCPServer, account: Account
) -> None:
    async with Client(server) as client:
        result = await client.call_tool(
            "get_account_transactions", {"account_id": account.id}
        )

    assert not result.is_error
    assert result.structured_content["result"][0]["amount"] == "100.00"
