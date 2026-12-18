"""Casos de uso de tarjetas: uno por cada tool MCP expuesta."""

from __future__ import annotations

from mcp_server.domain.errors import InputValidationError
from mcp_server.domain.models import Card, CardStatus
from mcp_server.domain.ports import CardsApiPort


async def get_customer_cards(cards_api: CardsApiPort, customer_id: str) -> list[Card]:
    if not customer_id.strip():
        raise InputValidationError("customer_id es requerido")
    return await cards_api.get_cards(customer_id)


async def get_card_status(cards_api: CardsApiPort, card_id: str) -> CardStatus:
    if not card_id.strip():
        raise InputValidationError("card_id es requerido")
    card = await cards_api.get_card(card_id)
    return card.status
