"""Mock de la API de cuentas para desarrollo local.

Expone, sobre datos de `mocks/data/accounts.json` y `mocks/data/transactions.json`:

GET /customers/{customer_id}/accounts/
GET /accounts/{account_id}/balance
GET /accounts/{account_id}/transaction
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query

DATA_DIR = Path(__file__).parent / "data"

app = FastAPI(title="Mock Accounts API")


def _load_json(filename: str) -> dict[str, Any]:
    with (DATA_DIR / filename).open(encoding="utf-8") as f:
        return json.load(f)


def _get_customer_accounts(customer_id: str) -> list[dict[str, Any]]:
    accounts_db = _load_json("accounts.json")
    account_ids = accounts_db["customers"].get(customer_id)
    if account_ids is None:
        raise HTTPException(
            status_code=404, detail=f"Cliente {customer_id} no encontrado"
        )
    return [accounts_db["accounts"][account_id] for account_id in account_ids]


def _get_account(account_id: str) -> dict[str, Any]:
    accounts_db = _load_json("accounts.json")
    account = accounts_db["accounts"].get(account_id)
    if account is None:
        raise HTTPException(
            status_code=404, detail=f"Cuenta {account_id} no encontrada"
        )
    return account


def _get_account_movements(
    account_id: str,
    date_from: str | None,
    date_to: str | None,
) -> list[dict[str, Any]]:
    transactions_db = _load_json("transactions.json")
    movements = transactions_db["accounts"].get(account_id)
    if movements is None:
        raise HTTPException(
            status_code=404, detail=f"Cuenta {account_id} no encontrada"
        )

    if date_from is not None:
        start = datetime.fromisoformat(date_from)
        movements = [m for m in movements if datetime.fromisoformat(m["date"]) >= start]
    if date_to is not None:
        end = datetime.fromisoformat(date_to)
        movements = [m for m in movements if datetime.fromisoformat(m["date"]) <= end]
    return movements


@app.get("/customers/{customer_id}/accounts/")
def get_customer_accounts(customer_id: str) -> list[dict[str, Any]]:
    return _get_customer_accounts(customer_id)


@app.get("/accounts/{account_id}/balance")
def get_account_balance(account_id: str) -> dict[str, Any]:
    return _get_account(account_id)["balance"]


@app.get("/accounts/{account_id}/transaction")
def get_account_transactions(
    account_id: str,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return _get_account_movements(account_id, date_from, date_to)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001)
