"""Tests del adaptador HTTP de cuentas (HttpAccountsApi) usando respx."""

from __future__ import annotations

from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
import pytest
import respx
from mcp_server.domain.errors import (
    AccountNotFoundError,
    ExternalServiceError,
    NotFoundError,
)
from mcp_server.infrastructure.clients.accounts_api import HttpAccountsApi

BASE_URL = "http://accounts-api.test"


@pytest.fixture
async def api() -> AsyncIterator[HttpAccountsApi]:
    client = HttpAccountsApi(BASE_URL)
    yield client
    await client.aclose()


@respx.mock
async def test_get_accounts_parses_response(api: HttpAccountsApi) -> None:
    respx.get(f"{BASE_URL}/customers/CUST-0001/accounts/").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "id": "ACC-0001",
                    "type": "ahorros",
                    "currency": "PEN",
                    "alias": "Cuenta Sueldo",
                    "balance": {
                        "available": "6433.70",
                        "current": "6433.70",
                        "currency": "PEN",
                    },
                }
            ],
        )
    )

    accounts = await api.get_accounts("CUST-0001")

    assert len(accounts) == 1
    assert accounts[0].id == "ACC-0001"
    assert accounts[0].balance.available == Decimal("6433.70")


@respx.mock
async def test_get_accounts_unknown_customer_raises_not_found(
    api: HttpAccountsApi,
) -> None:
    respx.get(f"{BASE_URL}/customers/CUST-9999/accounts/").mock(
        return_value=httpx.Response(404, json={"detail": "not found"})
    )

    with pytest.raises(NotFoundError):
        await api.get_accounts("CUST-9999")


@respx.mock
async def test_get_balance_unknown_account_raises_account_not_found(
    api: HttpAccountsApi,
) -> None:
    respx.get(f"{BASE_URL}/accounts/ACC-9999/balance").mock(
        return_value=httpx.Response(404, json={"detail": "not found"})
    )

    with pytest.raises(AccountNotFoundError):
        await api.get_balance("ACC-9999")


@respx.mock
async def test_get_movements_sends_date_range_as_query_params(
    api: HttpAccountsApi,
) -> None:
    route = respx.get(f"{BASE_URL}/accounts/ACC-0001/transaction").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "id": "MOV-0001",
                    "date": "2025-10-01T09:15:00",
                    "description": "Depósito",
                    "amount": "1500.00",
                    "type": "credito",
                    "balance_after": "6500.00",
                }
            ],
        )
    )

    movements = await api.get_movements(
        "ACC-0001", date_from="2025-10-01", date_to="2025-10-31"
    )

    assert route.calls.last.request.url.params["date_from"] == "2025-10-01"
    assert route.calls.last.request.url.params["date_to"] == "2025-10-31"
    assert movements[0].amount == Decimal("1500.00")


@respx.mock
async def test_get_accounts_server_error_raises_external_service_error(
    api: HttpAccountsApi,
) -> None:
    respx.get(f"{BASE_URL}/customers/CUST-0001/accounts/").mock(
        return_value=httpx.Response(500)
    )

    with pytest.raises(ExternalServiceError):
        await api.get_accounts("CUST-0001")
