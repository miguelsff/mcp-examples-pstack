"""Contrato HTTP de los ejemplos de cuentas y tarjetas, no de la demo de fraude."""

import httpx
import pytest

from mock_accounts_api import app as accounts
from mock_cards_api import app as cards


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "app, collection, product, timestamp, movement, label",
    [
        (accounts, "accounts", "ACC-0001", "2025-10-03T14:22:00", "MOV-0002", "Cuenta"),
        (cards, "cards", "CARD-0001", "2025-10-11T18:25:00", "MOV-1002", "Tarjeta"),
    ],
)
async def test_example_product_api(app, collection, product, timestamp, movement, label):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        products = await client.get(f"/customers/CUST-0001/{collection}/")
        assert products.status_code == 200
        assert product in [item["id"] for item in products.json()]

        response = await client.get(
            f"/{collection}/{product}/transaction",
            params={"date_from": timestamp, "date_to": timestamp},
        )
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [movement]

        missing = await client.get(f"/{collection}/unknown/transaction")
        assert missing.status_code == 404
        assert missing.json()["detail"] == f"{label} unknown no encontrada"

        unknown = await client.get(f"/customers/unknown/{collection}/")
        assert unknown.status_code == 404
        assert unknown.json()["detail"] == "Cliente unknown no encontrado"
