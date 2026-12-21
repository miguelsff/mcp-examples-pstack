"""Mock de la API de cuentas para desarrollo local.

Expone, sobre datos de `mocks/data/accounts.json` y `mocks/data/transactions.json`:

GET /customers/{customer_id}/accounts/
GET /accounts/{account_id}/balance
GET /accounts/{account_id}/transaction
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Query

from example_products import Products

app = FastAPI(title="Mock Accounts API")
accounts = Products("accounts", "Cuenta")


@app.get("/customers/{customer_id}/accounts/")
def get_customer_accounts(customer_id: str) -> list[dict[str, Any]]:
    return accounts.for_customer(customer_id)


@app.get("/accounts/{account_id}/balance")
def get_account_balance(account_id: str) -> dict[str, Any]:
    return accounts.get(account_id)["balance"]


@app.get("/accounts/{account_id}/transaction")
def get_account_transactions(
    account_id: str,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return accounts.movements(account_id, date_from, date_to)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001)
