"""Casos de uso de cuentas: uno por cada tool MCP expuesta."""

from __future__ import annotations

import re
from datetime import datetime

from mcp_server.domain.errors import InputValidationError
from mcp_server.domain.models import Account, Balance, Movement
from mcp_server.domain.ports import AccountsApiPort


def parse_local_date(value: str) -> datetime:
    """Contrato local: ISO extendido sin offset; no se infiere una zona horaria."""
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?)?", value
    ):
        raise InputValidationError("la fecha debe ser ISO sin zona horaria")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise InputValidationError("fecha inválida") from exc


def _validate_date_range(date_from: str | None, date_to: str | None) -> None:
    start = parse_local_date(date_from) if date_from is not None else None
    end = parse_local_date(date_to) if date_to is not None else None
    if start is not None and end is not None and start > end:
        raise InputValidationError("date_from no puede ser posterior a date_to")


async def get_customer_accounts(
    accounts_api: AccountsApiPort, customer_id: str
) -> list[Account]:
    if not customer_id.strip():
        raise InputValidationError("customer_id es requerido")
    return await accounts_api.get_accounts(customer_id)


async def get_account_balance(
    accounts_api: AccountsApiPort, account_id: str
) -> Balance:
    if not account_id.strip():
        raise InputValidationError("account_id es requerido")
    return await accounts_api.get_balance(account_id)


async def get_account_transactions(
    accounts_api: AccountsApiPort,
    account_id: str,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
) -> list[Movement]:
    if not account_id.strip():
        raise InputValidationError("account_id es requerido")
    _validate_date_range(date_from, date_to)
    return await accounts_api.get_movements(
        account_id, date_from=date_from, date_to=date_to
    )
