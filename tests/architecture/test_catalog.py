import httpx
import pytest

from calculation import add


def test_add_is_a_pure_rule():
    assert add(2, 5) == 7
    assert add(-2, 5) == 3


def test_authorized_calculation(client, case, server):
    assert [tool["name"] for tool in client.tools()] == [case.name]
    before = server.executions()
    result = client.call(case.name, case.arguments)["result"]
    assert not result["isError"]
    assert result["structuredContent"] == case.expected
    assert server.executions() == [*before, case.name]


def test_public_contract(client, case):
    operation, = client.tools()
    assert operation["name"] == case.name
    assert operation["title"] == case.title
    assert operation["description"] == case.description
    assert operation["annotations"] == {"readOnlyHint": True, "openWorldHint": False}
    assert "scope" not in operation
    inputs = operation["inputSchema"]
    assert inputs["type"] == "object" and inputs["additionalProperties"] is False
    assert set(inputs["required"]) == {"left", "right"}
    assert {field: prop["type"] for field, prop in inputs["properties"].items()} == {
        "left": "integer", "right": "integer",
    }
    outputs = operation["outputSchema"]
    assert outputs["type"] == "object" and outputs["required"] == ["value"]
    assert outputs["properties"]["value"]["type"] == "integer"


def test_call_without_credentials_is_rejected(server, case, client):
    before = server.executions()
    response = httpx.post(
        server.url + "/mcp", trust_env=False,
        headers={"Accept": "application/json, text/event-stream",
                 "MCP-Session-Id": client.http.headers["MCP-Session-Id"]},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
              "params": {"name": case.name, "arguments": case.arguments}},
    )
    assert response.status_code == 401
    assert response.json() == {"code": "invalid_credentials"}
    assert server.executions() == before


@pytest.mark.parametrize("client", ["denied"], indirect=True)
def test_missing_permission_blocks_discovery_and_direct_call(client, case, server):
    before = server.executions()
    assert client.tools() == []
    response = client.call(case.name, case.arguments)
    assert response["error"]["code"] == -32003
    assert server.executions() == before


def test_invalid_arguments_are_rejected_before_execution(client, case, server):
    before = server.executions()
    response = client.call(case.name, case.invalid)
    assert response["error"] == {"code": -32602, "message": "invalid_input"}
    assert server.executions() == before


@pytest.mark.parametrize("client", ["both"], indirect=True)
def test_available_but_unregistered_operation_is_inaccessible(client, case, server):
    before = server.executions()
    assert [tool["name"] for tool in client.tools()] == [case.name]
    response = client.call(case.unregistered, case.arguments)
    assert response["error"]["code"] == -32003
    assert server.executions() == before
