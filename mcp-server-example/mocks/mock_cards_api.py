"""Mock de la API de tarjetas para desarrollo local.

Expone, sobre datos de `mocks/data/cards.json` y `mocks/data/transactions.json`:

GET /customers/{customer_id}/cards/
GET /cards/{card_id}
GET /cards/{card_id}/status
GET /cards/{card_id}/transaction
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query

DATA_DIR = Path(__file__).parent / "data"

app = FastAPI(title="Mock Cards API")


def _load_json(filename: str) -> dict[str, Any]:
    with (DATA_DIR / filename).open(encoding="utf-8") as f:
        return json.load(f)


def _get_customer_cards(customer_id: str) -> list[dict[str, Any]]:
    cards_db = _load_json("cards.json")
    card_ids = cards_db["customers"].get(customer_id)
    if card_ids is None:
        raise HTTPException(
            status_code=404, detail=f"Cliente {customer_id} no encontrado"
        )
    return [cards_db["cards"][card_id] for card_id in card_ids]


def _get_card(card_id: str) -> dict[str, Any]:
    cards_db = _load_json("cards.json")
    card = cards_db["cards"].get(card_id)
    if card is None:
        raise HTTPException(status_code=404, detail=f"Tarjeta {card_id} no encontrada")
    return card


def _get_card_movements(
    card_id: str,
    date_from: str | None,
    date_to: str | None,
) -> list[dict[str, Any]]:
    transactions_db = _load_json("transactions.json")
    movements = transactions_db["cards"].get(card_id)
    if movements is None:
        raise HTTPException(status_code=404, detail=f"Tarjeta {card_id} no encontrada")

    if date_from is not None:
        start = datetime.fromisoformat(date_from)
        movements = [m for m in movements if datetime.fromisoformat(m["date"]) >= start]
    if date_to is not None:
        end = datetime.fromisoformat(date_to)
        movements = [m for m in movements if datetime.fromisoformat(m["date"]) <= end]
    return movements


@app.get("/customers/{customer_id}/cards/")
def get_customer_cards(customer_id: str) -> list[dict[str, Any]]:
    return _get_customer_cards(customer_id)


@app.get("/cards/{card_id}")
def get_card(card_id: str) -> dict[str, Any]:
    return _get_card(card_id)


@app.get("/cards/{card_id}/status")
def get_card_status(card_id: str) -> dict[str, Any]:
    card = _get_card(card_id)
    return {"id": card["id"], "status": card["status"]}


@app.get("/cards/{card_id}/transaction")
def get_card_transactions(
    card_id: str,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    return _get_card_movements(card_id, date_from, date_to)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8002)
