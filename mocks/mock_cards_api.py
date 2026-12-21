"""Mock de la API de tarjetas para desarrollo local.

Expone, sobre datos de `mocks/data/cards.json` y `mocks/data/transactions.json`:

GET /customers/{customer_id}/cards/
GET /cards/{card_id}
GET /cards/{card_id}/status
GET /cards/{card_id}/transaction
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Query

from example_products import Products

app = FastAPI(title="Mock Cards API")
cards = Products("cards", "Tarjeta")


@app.get("/customers/{customer_id}/cards/")
def get_customer_cards(customer_id: str) -> list[dict[str, Any]]:
    return cards.for_customer(customer_id)


@app.get("/cards/{card_id}")
def get_card(card_id: str) -> dict[str, Any]:
    return cards.get(card_id)


@app.get("/cards/{card_id}/status")
def get_card_status(card_id: str) -> dict[str, Any]:
    card = cards.get(card_id)
    return {"id": card["id"], "status": card["status"]}


@app.get("/cards/{card_id}/transaction")
def get_card_transactions(
    card_id: str,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return cards.movements(card_id, date_from, date_to)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8002)
