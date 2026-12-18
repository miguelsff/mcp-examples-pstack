"""Propiedad de recursos, arranque parcial y fallos de cierre."""

import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from mcp import Client
from mcp_server.infrastructure import bootstrap
from mcp_server.infrastructure.bootstrap import Container
from mcp_server.infrastructure.mcp import server as server_module


def empty_container():
    # Estos tests no ejecutan consultas: sus puertos nunca deben llamarse.
    return Container(SimpleNamespace(), SimpleNamespace(), SimpleNamespace())


def test_import_and_factory_do_not_construct_clients(monkeypatch):
    constructors = []
    for name in (
        "HttpAccountsApi",
        "HttpCardsApi",
        "AsyncOpenAI",
        "OpenAIChatCompletionClient",
    ):
        spy = Mock(side_effect=AssertionError("cliente construido durante importación"))
        monkeypatch.setattr(bootstrap, name, spy)
        constructors.append(spy)
    importlib.reload(server_module)
    assert server_module.create_server() is not server_module.create_server()
    for spy in constructors:
        spy.assert_not_called()


async def test_injected_container_remains_owned_by_caller():
    container = empty_container()
    close = AsyncMock()
    container._resources.push_async_callback(close)
    async with Client(server_module.create_server(container=container)) as client:
        result = await client.call_tool(
            "calculate_installment", {"capital": "1000", "tasa": "0.02", "plazo": 12}
        )
        assert result.structured_content == {"result": "94.56"}
    close.assert_not_awaited()
    await container.aclose()
    close.assert_awaited_once()


async def test_owned_container_is_built_on_start_and_closed(monkeypatch):
    container = empty_container()
    close = AsyncMock()
    container._resources.push_async_callback(close)
    build = AsyncMock(return_value=container)
    monkeypatch.setattr(server_module, "build_container", build)
    server = server_module.create_server()
    build.assert_not_called()
    async with Client(server):
        build.assert_awaited_once()
        close.assert_not_awaited()
    close.assert_awaited_once()


async def test_all_closes_run_even_when_one_fails():
    container = empty_container()
    first = AsyncMock()
    failing = AsyncMock(side_effect=RuntimeError("close failed"))
    last = AsyncMock()
    for close in (first, failing, last):
        container._resources.push_async_callback(close)
    with pytest.raises(RuntimeError):
        await container.aclose()
    for close in (first, failing, last):
        close.assert_awaited_once()
    await container.aclose()  # La pila ya quedó vacía.


async def test_partial_startup_closes_previously_constructed_client(monkeypatch):
    accounts = SimpleNamespace(aclose=AsyncMock())
    monkeypatch.setattr(bootstrap, "HttpAccountsApi", Mock(return_value=accounts))
    monkeypatch.setattr(
        bootstrap, "HttpCardsApi", Mock(side_effect=RuntimeError("startup failed"))
    )
    with pytest.raises(RuntimeError):
        await bootstrap.build_container()
    accounts.aclose.assert_awaited_once()


async def test_two_injected_servers_have_independent_resources():
    left, right = empty_container(), empty_container()
    left_close, right_close = AsyncMock(), AsyncMock()
    left._resources.push_async_callback(left_close)
    right._resources.push_async_callback(right_close)
    async with (
        Client(server_module.create_server(container=left)),
        Client(server_module.create_server(container=right)),
    ):
        pass
    await left.aclose()
    left_close.assert_awaited_once()
    right_close.assert_not_awaited()
    await right.aclose()
    right_close.assert_awaited_once()
