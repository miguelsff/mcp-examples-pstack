"""Tests del adapter AgentFrameworkToolsClient, in-process contra un MCPServer fake."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from agent_framework import MCPStreamableHTTPTool
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp_client.domain.dto import MovementDTO
from mcp_client.domain.errors import ToolCallError
from mcp_client.infrastructure.mcp.agent_tools_client import AgentFrameworkToolsClient


@asynccontextmanager
async def _connected_client(
    fake_server: MCPServer,
) -> AsyncIterator[AgentFrameworkToolsClient]:
    # Todo el ciclo de vida corre en la misma task del test: un fixture con yield que
    # cruza el límite setup/teardown dispara "cancel scope in different task" en anyio.
    async with Client(fake_server) as entered:
        tool = MCPStreamableHTTPTool(name="test-mcp-client", mcp_client=entered)
        client = AgentFrameworkToolsClient(tool)
        async with client:
            yield client


async def test_list_tool_names_returns_every_registered_tool(
    fake_server: MCPServer,
) -> None:
    async with _connected_client(fake_server) as tools_client:
        names = await tools_client.list_tool_names()

    assert names == {
        "get_customer_accounts",
        "get_account_balance",
        "get_account_transactions",
        "get_customer_cards",
        "get_card_status",
        "calculate_installment",
        "summarize_transactions",
    }


async def test_get_customer_accounts_returns_account_dtos(
    fake_server: MCPServer,
) -> None:
    async with _connected_client(fake_server) as tools_client:
        accounts = await tools_client.get_customer_accounts("CUST-0001")

    assert len(accounts) == 1
    assert accounts[0].id == "ACC-0001"
    assert accounts[0].balance.available == "100.00"


async def test_get_customer_accounts_unknown_customer_raises_tool_call_error(
    fake_server: MCPServer,
) -> None:
    async with _connected_client(fake_server) as tools_client:
        with pytest.raises(ToolCallError):
            await tools_client.get_customer_accounts("CUST-9999")


async def test_get_account_balance_returns_balance_dto(fake_server: MCPServer) -> None:
    async with _connected_client(fake_server) as tools_client:
        balance = await tools_client.get_account_balance("ACC-0001")

    assert balance.currency == "PEN"
    assert balance.available == "100.00"


async def test_get_account_balance_unknown_account_raises_tool_call_error(
    fake_server: MCPServer,
) -> None:
    async with _connected_client(fake_server) as tools_client:
        with pytest.raises(ToolCallError):
            await tools_client.get_account_balance("ACC-9999")


async def test_get_account_transactions_returns_movement_dtos(
    fake_server: MCPServer,
) -> None:
    async with _connected_client(fake_server) as tools_client:
        movements = await tools_client.get_account_transactions("ACC-0001")

    assert movements == [
        MovementDTO(
            id="MOV-0001",
            date="2026-01-01T00:00:00",
            description="compra",
            amount="10.00",
            type="debito",
        )
    ]


async def test_get_customer_cards_returns_card_dtos(fake_server: MCPServer) -> None:
    async with _connected_client(fake_server) as tools_client:
        cards = await tools_client.get_customer_cards("CUST-0001")

    assert len(cards) == 1
    assert cards[0].id == "CARD-0001"


async def test_get_card_status_returns_status_string(fake_server: MCPServer) -> None:
    async with _connected_client(fake_server) as tools_client:
        status = await tools_client.get_card_status("CARD-0001")

    assert status == "activa"


async def test_get_card_status_unknown_card_raises_tool_call_error(
    fake_server: MCPServer,
) -> None:
    async with _connected_client(fake_server) as tools_client:
        with pytest.raises(ToolCallError):
            await tools_client.get_card_status("CARD-9999")


async def test_calculate_installment_returns_quote_string(
    fake_server: MCPServer,
) -> None:
    async with _connected_client(fake_server) as tools_client:
        quote = await tools_client.calculate_installment("1000", "0.02", 12)

    assert quote == "94.56"


async def test_summarize_transactions_returns_summary_string(
    fake_server: MCPServer,
) -> None:
    async with _connected_client(fake_server) as tools_client:
        movements = await tools_client.get_account_transactions("ACC-0001")
        summary = await tools_client.summarize_transactions(movements)

    assert summary == "resumen de 1 movimiento(s)"
