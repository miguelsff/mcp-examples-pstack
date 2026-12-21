"""Dos clientes reales del canal ante el mismo catálogo de cálculo."""
import asyncio
from time import time

import jwt
import pytest

from session_stack import authority, channel, stack


pytestmark = [
    pytest.mark.asyncio(loop_scope="module"),
    pytest.mark.parametrize("direct", [False, True], ids=["gateway", "server"]),
]


async def test_clients_keep_their_grants_across_interleaved_calls(channel, case, direct):
    a = await channel.open("cliente-a", direct=direct)
    b = await channel.open("cliente-b", direct=direct)

    assert [t["name"] for t in await a.tools()] == [case.name]
    assert await b.tools() == []
    before = channel.server.executions()
    denied = await b.call(case.name, case.arguments)
    assert denied["error"]["code"] == -32003
    assert channel.server.executions() == before
    result = await a.call(case.name, case.arguments)
    assert result["result"]["structuredContent"] == case.expected
    assert channel.server.executions() == [*before, case.name]
    assert await b.tools() == []
    assert channel.host_requests == ["/cas/login", "/cas/exchange/mcp"] * 2


def payload(session):
    bearer = session.headers["Authorization"].removeprefix("Bearer ")
    return jwt.decode(bearer, options={"verify_signature": False})


def sign(channel, claims):
    return "Bearer " + jwt.encode(claims, channel.server.key, algorithm="RS256")


async def test_each_request_checks_the_token_before_reaching_cas(channel, case, direct):
    a = await channel.open("cliente-a", direct=direct)
    assert [t["name"] for t in await a.tools()] == [case.name]
    claims = payload(a)
    original = a.headers.pop("Authorization")
    before = channel.server.executions()
    channel.introspections = 0
    for token in (
        None,
        original.rsplit(".", 1)[0] + ".AAAA",
        sign(channel, claims | {"iss": "http://127.0.0.1:9000/other"}),
        sign(channel, claims | {"aud": "http://127.0.0.1:8300/bank"}),
    ):
        if token:
            a.headers["Authorization"] = token
        response = await a.rpc("tools/call", name=case.name, arguments=case.arguments)
        assert response.status_code == 401
        assert response.json() == {"code": "invalid_credentials"}
    assert not channel.introspections
    assert channel.server.executions() == before


async def test_expiration_after_discovery_blocks_the_next_operation(channel, case, direct):
    a = await channel.open("cliente-a", direct=direct)
    deadline = int(time()) + 2
    a.headers["Authorization"] = sign(channel, payload(a) | {"exp": deadline})
    assert [t["name"] for t in await a.tools()] == [case.name]
    channel.introspections = 0
    before = channel.server.executions()
    await asyncio.sleep(max(0, deadline - time()))
    response = await a.rpc("tools/call", name=case.name, arguments=case.arguments)
    assert response.status_code == 401
    assert not channel.introspections
    assert channel.server.executions() == before


async def test_unverifiable_session_cannot_execute_while_another_continues(channel, case, direct):
    first = await channel.open("cliente-a", direct=direct)
    second = await channel.open("cliente-a", direct=direct)
    assert [t["name"] for t in await first.tools()] == [case.name]
    before = channel.server.executions()
    channel.outage = first.headers["Authorization"]
    response = await first.rpc("tools/call", name=case.name, arguments=case.arguments)
    assert response.status_code == 503
    assert response.json() == {"code": "dependency_unavailable"}
    assert channel.server.executions() == before
    answer = await second.call(case.name, case.arguments)
    assert answer["result"]["structuredContent"] == case.expected
    assert channel.server.executions() == [*before, case.name]
