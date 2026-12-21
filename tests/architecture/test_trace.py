"""La traza local tampoco inventa una ejecución al sustituir todas las herramientas."""
import json
from uuid import uuid4

import pytest

from session_stack import authority, channel, stack


@pytest.mark.asyncio(loop_scope="module")
async def test_server_does_not_report_execution_for_missing_permission(channel, case):
    client = await channel.open("cliente-b", direct=True)
    client.headers["X-Request-Id"] = uuid4().hex
    before = channel.server.executions()
    response = await client.rpc("tools/call", name=case.name, arguments=case.arguments)
    assert response.json()["error"]["code"] == -32003
    assert channel.server.executions() == before
    denial, = json.loads(response.headers["X-Server-Steps"])
    assert denial[:2] == ["Server", "validate"] and denial[-1] == "denied"
