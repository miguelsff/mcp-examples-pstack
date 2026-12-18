"""Adaptador HTTP de tarjetas; fallos y validación aislados del dominio."""

from __future__ import annotations

from typing import TypeVar
from urllib.parse import quote

import httpx
from mcp_server.domain.errors import (
    CardNotFoundError,
    ExternalServiceError,
    ExternalTimeoutError,
    InvalidExternalResponseError,
    NotFoundError,
)
from mcp_server.domain.models import Card, Movement
from mcp_server.domain.ports import CardsApiPort
from pydantic import TypeAdapter, ValidationError

_SERVICE_NAME = "cards-api"
_CARDS = TypeAdapter(list[Card])
_CARD = TypeAdapter(Card)
_MOVEMENTS = TypeAdapter(list[Movement])
T = TypeVar("T")


def _decode(response: httpx.Response, schema: TypeAdapter[T]) -> T:
    try:
        return schema.validate_json(response.content)
    except (ValidationError, ValueError, TypeError) as exc:
        raise InvalidExternalResponseError(_SERVICE_NAME) from exc


class HttpCardsApi(CardsApiPort):
    def __init__(self, base_url: str, *, timeout: float = 10.0) -> None:
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def get_cards(self, customer_id: str) -> list[Card]:
        response = await self._get(f"/customers/{quote(customer_id, safe='')}/cards/")
        if response.status_code == 404:
            raise NotFoundError("cliente no encontrado")
        self._raise_for_unexpected_status(response)
        return _decode(response, _CARDS)

    async def get_card(self, card_id: str) -> Card:
        response = await self._get(f"/cards/{quote(card_id, safe='')}")
        if response.status_code == 404:
            raise CardNotFoundError(card_id)
        self._raise_for_unexpected_status(response)
        return _decode(response, _CARD)

    async def get_movements(
        self,
        card_id: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[Movement]:
        params = {
            k: v
            for k, v in {"date_from": date_from, "date_to": date_to}.items()
            if v is not None
        }
        response = await self._get(
            f"/cards/{quote(card_id, safe='')}/transaction", params=params
        )
        if response.status_code == 404:
            raise CardNotFoundError(card_id)
        self._raise_for_unexpected_status(response)
        return _decode(response, _MOVEMENTS)

    async def _get(
        self, path: str, *, params: dict[str, str] | None = None
    ) -> httpx.Response:
        try:
            return await self._client.get(path, params=params)
        except httpx.TimeoutException as exc:
            raise ExternalTimeoutError(_SERVICE_NAME) from exc
        except httpx.HTTPError as exc:
            raise ExternalServiceError(_SERVICE_NAME) from exc

    def _raise_for_unexpected_status(self, response: httpx.Response) -> None:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ExternalServiceError(_SERVICE_NAME) from exc
