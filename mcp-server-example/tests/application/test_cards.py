"""Tests de los casos de uso de tarjetas."""

from __future__ import annotations

import pytest
from mcp_server.application.cards import get_card_status, get_customer_cards
from mcp_server.domain.errors import CardNotFoundError, NotFoundError
from mcp_server.domain.models import CardStatus


async def test_get_customer_cards_returns_customer_cards(cards_api, credit_card):
    cards = await get_customer_cards(cards_api, "CUST-0001")

    assert cards == [credit_card]


async def test_get_customer_cards_blank_customer_id_raises_value_error(cards_api):
    with pytest.raises(ValueError):
        await get_customer_cards(cards_api, "")


async def test_get_customer_cards_unknown_customer_propagates_not_found(cards_api):
    with pytest.raises(NotFoundError):
        await get_customer_cards(cards_api, "CUST-9999")


async def test_get_card_status_returns_active(cards_api, credit_card):
    status = await get_card_status(cards_api, credit_card.id)

    assert status is CardStatus.ACTIVE


async def test_get_card_status_returns_blocked(cards_api, blocked_card):
    status = await get_card_status(cards_api, blocked_card.id)

    assert status is CardStatus.BLOCKED


async def test_get_card_status_blank_card_id_raises_value_error(cards_api):
    with pytest.raises(ValueError):
        await get_card_status(cards_api, "")


async def test_get_card_status_unknown_card_propagates_not_found(cards_api):
    with pytest.raises(CardNotFoundError):
        await get_card_status(cards_api, "CARD-9999")
