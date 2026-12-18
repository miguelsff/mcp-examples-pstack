"""Tests del adaptador HTTP de tarjetas (HttpCardsApi) usando respx."""

from __future__ import annotations

from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
import pytest
import respx
from mcp_server.domain.errors import (
    CardNotFoundError,
    ExternalServiceError,
    NotFoundError,
)
from mcp_server.domain.models import CardStatus
from mcp_server.infrastructure.clients.cards_api import HttpCardsApi

BASE_URL = "http://cards-api.test"


@pytest.fixture
async def api() -> AsyncIterator[HttpCardsApi]:
    client = HttpCardsApi(BASE_URL)
    yield client
    await client.aclose()


@respx.mock
async def test_get_cards_parses_response(api: HttpCardsApi) -> None:
    respx.get(f"{BASE_URL}/customers/CUST-0001/cards/").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "id": "CARD-0001",
                    "type": "credito",
                    "last_four_digits": "4521",
                    "status": "activa",
                    "currency": "PEN",
                    "credit_limit": "5000.00",
                    "available_credit": "4315.60",
                }
            ],
        )
    )

    cards = await api.get_cards("CUST-0001")

    assert len(cards) == 1
    assert cards[0].id == "CARD-0001"
    assert cards[0].credit_limit == Decimal("5000.00")


@respx.mock
async def test_get_cards_unknown_customer_raises_not_found(api: HttpCardsApi) -> None:
    respx.get(f"{BASE_URL}/customers/CUST-9999/cards/").mock(
        return_value=httpx.Response(404)
    )

    with pytest.raises(NotFoundError):
        await api.get_cards("CUST-9999")


@respx.mock
async def test_get_card_returns_full_detail(api: HttpCardsApi) -> None:
    respx.get(f"{BASE_URL}/cards/CARD-0003").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "CARD-0003",
                "type": "credito",
                "last_four_digits": "3012",
                "status": "bloqueada",
                "currency": "PEN",
                "credit_limit": "2500.00",
                "available_credit": "2500.00",
            },
        )
    )

    card = await api.get_card("CARD-0003")

    assert card.status == CardStatus.BLOCKED


@respx.mock
async def test_get_card_unknown_raises_card_not_found(api: HttpCardsApi) -> None:
    respx.get(f"{BASE_URL}/cards/CARD-9999").mock(return_value=httpx.Response(404))

    with pytest.raises(CardNotFoundError):
        await api.get_card("CARD-9999")


@respx.mock
async def test_get_movements_sends_date_range_as_query_params(
    api: HttpCardsApi,
) -> None:
    route = respx.get(f"{BASE_URL}/cards/CARD-0001/transaction").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "id": "MOV-1001",
                    "date": "2025-10-04T13:00:00",
                    "description": "Compra en restaurante",
                    "amount": "-85.40",
                    "type": "debito",
                    "balance_after": None,
                }
            ],
        )
    )

    movements = await api.get_movements(
        "CARD-0001", date_from="2025-10-01", date_to="2025-10-31"
    )

    assert route.calls.last.request.url.params["date_from"] == "2025-10-01"
    assert movements[0].amount == Decimal("-85.40")


@respx.mock
async def test_get_movements_unknown_card_raises_card_not_found(
    api: HttpCardsApi,
) -> None:
    respx.get(f"{BASE_URL}/cards/CARD-9999/transaction").mock(
        return_value=httpx.Response(404)
    )

    with pytest.raises(CardNotFoundError):
        await api.get_movements("CARD-9999")


@respx.mock
async def test_get_cards_server_error_raises_external_service_error(
    api: HttpCardsApi,
) -> None:
    respx.get(f"{BASE_URL}/customers/CUST-0001/cards/").mock(
        return_value=httpx.Response(500)
    )

    with pytest.raises(ExternalServiceError):
        await api.get_cards("CUST-0001")
