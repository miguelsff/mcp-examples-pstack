"""Tests de las tools MCP de tarjetas (MCPServer in-process vía mcp.Client)."""

from __future__ import annotations

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp_server.domain.models import Card
from mcp_server.infrastructure.bootstrap import Container
from mcp_server.infrastructure.mcp.server import create_server


@pytest.fixture
def server(accounts_api, cards_api, summary_generator) -> MCPServer:
    return create_server(
        container=Container(accounts_api, cards_api, summary_generator)
    )


async def test_registers_the_three_card_tools(server: MCPServer) -> None:
    async with Client(server) as client:
        tools = await client.list_tools()

    assert {tool.name for tool in tools.tools} >= {
        "get_customer_cards",
        "get_card_status",
        "calculate_installment",
    }


async def test_get_customer_cards_returns_serialized_cards(
    server: MCPServer, credit_card: Card
) -> None:
    async with Client(server) as client:
        result = await client.call_tool(
            "get_customer_cards", {"customer_id": "CUST-0001"}
        )

    assert not result.is_error
    assert result.structured_content["result"][0]["id"] == credit_card.id
    assert result.structured_content["result"][0]["credit_limit"] == "5000.00"


async def test_get_customer_cards_unknown_customer_is_error(server: MCPServer) -> None:
    async with Client(server) as client:
        result = await client.call_tool(
            "get_customer_cards", {"customer_id": "CUST-9999"}
        )

    assert result.is_error


async def test_get_card_status_returns_status_value(
    server: MCPServer, credit_card: Card
) -> None:
    async with Client(server) as client:
        result = await client.call_tool("get_card_status", {"card_id": credit_card.id})

    assert not result.is_error
    assert result.structured_content == {"result": "activa"}


async def test_get_card_status_unknown_card_is_error(server: MCPServer) -> None:
    async with Client(server) as client:
        result = await client.call_tool("get_card_status", {"card_id": "CARD-9999"})

    assert result.is_error


async def test_calculate_installment_returns_rounded_quota(server: MCPServer) -> None:
    async with Client(server) as client:
        result = await client.call_tool(
            "calculate_installment", {"capital": "1000", "tasa": "0.02", "plazo": 12}
        )

    assert not result.is_error
    assert result.structured_content == {"result": "94.56"}
