"""Tests de los casos de uso de cuentas."""

from __future__ import annotations

import pytest
from mcp_server.application.accounts import (
    get_account_balance,
    get_account_transactions,
    get_customer_accounts,
)
from mcp_server.domain.errors import AccountNotFoundError, NotFoundError


async def test_get_customer_accounts_returns_customer_accounts(accounts_api, account):
    accounts = await get_customer_accounts(accounts_api, "CUST-0001")

    assert accounts == [account]


async def test_get_customer_accounts_blank_customer_id_raises_value_error(accounts_api):
    with pytest.raises(ValueError):
        await get_customer_accounts(accounts_api, "")


async def test_get_customer_accounts_unknown_customer_propagates_not_found(
    accounts_api,
):
    with pytest.raises(NotFoundError):
        await get_customer_accounts(accounts_api, "CUST-9999")


async def test_get_account_balance_returns_balance(accounts_api, account):
    balance = await get_account_balance(accounts_api, account.id)

    assert balance == account.balance


async def test_get_account_balance_unknown_account_propagates_not_found(accounts_api):
    with pytest.raises(AccountNotFoundError):
        await get_account_balance(accounts_api, "ACC-9999")


async def test_get_account_transactions_returns_movements(
    accounts_api, account, account_movements
):
    movements = await get_account_transactions(accounts_api, account.id)

    assert movements == account_movements


async def test_get_account_transactions_blank_account_id_raises_value_error(
    accounts_api,
):
    with pytest.raises(ValueError):
        await get_account_transactions(accounts_api, "")


async def test_get_account_transactions_invalid_date_range_raises_without_calling_port(
    accounts_api, account
):
    with pytest.raises(ValueError):
        await get_account_transactions(
            accounts_api, account.id, date_from="2025-10-15", date_to="2025-10-01"
        )
