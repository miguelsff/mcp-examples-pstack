"""Fallos reales de HTTP simulados en transporte; cada petición se ejecuta una vez."""

import httpx
import pytest
import respx
from mcp_server.domain.errors import (
    ExternalServiceError,
    ExternalTimeoutError,
    InvalidExternalResponseError,
)
from mcp_server.infrastructure.clients.accounts_api import HttpAccountsApi
from mcp_server.infrastructure.clients.cards_api import HttpCardsApi

ADAPTERS = [
    (HttpAccountsApi, "/accounts/ACC-1/balance", "get_balance", "ACC-1"),
    (HttpCardsApi, "/cards/CARD-1", "get_card", "CARD-1"),
]
BASE = "http://provider.test"


@pytest.mark.parametrize("adapter,path,method,identifier", ADAPTERS)
@pytest.mark.parametrize("status", [401, 403, 429, 500])
@respx.mock
async def test_http_failures_are_safe_and_not_retried(
    adapter, path, method, identifier, status
):
    route = respx.get(BASE + path).respond(status, text="private-upstream-body")
    client = adapter(BASE)
    try:
        with pytest.raises(ExternalServiceError) as error:
            await getattr(client, method)(identifier)
        assert "private-upstream-body" not in str(error.value)
        assert "http://" not in str(error.value)
        assert len(route.calls) == 1
    finally:
        await client.aclose()


@pytest.mark.parametrize("adapter,path,method,identifier", ADAPTERS)
@pytest.mark.parametrize("body", ["not-json", "{}", "[]", '{"available":"NaN"}'])
@respx.mock
async def test_invalid_provider_response_is_distinct(
    adapter, path, method, identifier, body
):
    respx.get(BASE + path).respond(200, text=body)
    client = adapter(BASE)
    try:
        with pytest.raises(InvalidExternalResponseError):
            await getattr(client, method)(identifier)
    finally:
        await client.aclose()


@pytest.mark.parametrize("adapter,path,method,identifier", ADAPTERS)
@pytest.mark.parametrize(
    "exception,expected",
    [
        (httpx.ReadTimeout("private"), ExternalTimeoutError),
        (httpx.ConnectError("private"), ExternalServiceError),
    ],
)
@respx.mock
async def test_transport_error_categories(
    adapter, path, method, identifier, exception, expected
):
    route = respx.get(BASE + path).mock(side_effect=exception)
    client = adapter(BASE)
    try:
        with pytest.raises(expected) as error:
            await getattr(client, method)(identifier)
        assert "private" not in str(error.value)
        assert len(route.calls) == 1
    finally:
        await client.aclose()
