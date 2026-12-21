"""Lectura de los datos sintéticos compartidos por las dos API de ejemplo."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException


def _load(name: str) -> dict[str, Any]:
    path = Path(__file__).parent / "data" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Products:
    collection: str
    label: str

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        data = _load(self.collection)
        ids = data["customers"].get(customer_id)
        if ids is None:
            raise HTTPException(404, detail=f"Cliente {customer_id} no encontrado")
        return [data[self.collection][product_id] for product_id in ids]

    def _lookup(self, source: str, product_id: str) -> Any:
        item = _load(source)[self.collection].get(product_id)
        if item is None:
            raise HTTPException(404, detail=f"{self.label} {product_id} no encontrada")
        return item

    def get(self, product_id: str) -> dict[str, Any]:
        return self._lookup(self.collection, product_id)

    def movements(
        self, product_id: str, date_from: str | None, date_to: str | None
    ) -> list[dict[str, Any]]:
        rows = self._lookup("transactions", product_id)
        if date_from is not None:
            start = datetime.fromisoformat(date_from)
            rows = [m for m in rows if datetime.fromisoformat(m["date"]) >= start]
        if date_to is not None:
            end = datetime.fromisoformat(date_to)
            rows = [m for m in rows if datetime.fromisoformat(m["date"]) <= end]
        return rows
