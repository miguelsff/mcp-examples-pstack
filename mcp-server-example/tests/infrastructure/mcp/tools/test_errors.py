"""Frontera MCP real, incluidos errores de validación anteriores al cuerpo."""

import json
from unittest.mock import AsyncMock

import pytest
from mcp import Client
from mcp_server.domain.errors import (
    ExternalServiceError,
    ExternalTimeoutError,
    InvalidExternalResponseError,
)
from mcp_server.infrastructure.bootstrap import Container
from mcp_server.infrastructure.mcp.errors import ERROR_MESSAGES
from mcp_server.infrastructure.mcp.server import create_server


@pytest.fixture
def server(accounts_api, cards_api, summary_generator):
    return create_server(
        container=Container(accounts_api, cards_api, summary_generator)
    )


def assert_error(result, code):
    assert result.is_error
    assert result.structured_content is None
    assert json.loads(result.content[0].text) == {
        "error": {"code": code, "message": ERROR_MESSAGES[code]},
    }


@pytest.mark.parametrize(
    "name,arguments",
    [
        ("get_customer_accounts", {}),
        ("get_customer_accounts", {"customer_id": "  "}),
        (
            "get_account_transactions",
            {"account_id": "ACC-0001", "date_from": "2025-01-01Z"},
        ),
        (
            "get_account_transactions",
            {
                "account_id": "ACC-0001",
                "date_from": "2025-01-01T00:00:00+00:00",
                "date_to": "2025-01-02T00:00:00+00:00",
            },
        ),
        (
            "get_account_transactions",
            {"account_id": "ACC-0001", "date_to": "2025-99-99"},
        ),
        (
            "get_account_transactions",
            {
                "account_id": "ACC-0001",
                "date_from": "2025-12-31",
                "date_to": "2025-01-01",
            },
        ),
        ("calculate_installment", {"capital": "NaN", "tasa": "0.02", "plazo": 12}),
        ("calculate_installment", {"capital": "1000", "tasa": "Infinity", "plazo": 12}),
        ("calculate_installment", {"capital": "1000", "tasa": "0.02", "plazo": True}),
        ("summarize_transactions", {"movements": [{"id": "MOV-1"}]}),
    ],
)
async def test_invalid_arguments_are_safe_before_ports(
    server, accounts_api, summary_generator, name, arguments
):
    accounts_api.get_accounts = AsyncMock(side_effect=AssertionError("no consultar"))
    accounts_api.get_movements = AsyncMock(side_effect=AssertionError("no consultar"))
    async with Client(server) as client:
        result = await client.call_tool(name, arguments)
    assert_error(result, "INVALID_ARGUMENT")
    accounts_api.get_accounts.assert_not_called()
    accounts_api.get_movements.assert_not_called()
    assert summary_generator.calls == []


@pytest.mark.parametrize(
    "error,code",
    [
        (ExternalTimeoutError("accounts-api"), "UPSTREAM_TIMEOUT"),
        (ExternalServiceError("accounts-api"), "UPSTREAM_UNAVAILABLE"),
        (InvalidExternalResponseError("accounts-api"), "INVALID_UPSTREAM_RESPONSE"),
        (ValueError("token=never-print-this"), "INTERNAL_ERROR"),
    ],
)
async def test_provider_errors_do_not_leak_to_results_or_logs(
    server, accounts_api, caplog, error, code
):
    accounts_api.get_accounts = AsyncMock(side_effect=error)
    async with Client(server) as client:
        result = await client.call_tool(
            "get_customer_accounts", {"customer_id": "CUST-0001"}
        )
    assert_error(result, code)
    assert "never-print-this" not in result.content[0].text + caplog.text


async def test_unknown_tool_is_a_tool_error(server):
    async with Client(server) as client:
        result = await client.call_tool("does_not_exist", {})
    assert_error(result, "NOT_FOUND")
