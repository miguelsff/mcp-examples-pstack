import pytest


@pytest.mark.parametrize("server, client, name, arguments, expected", [
    ("registry.py", "tools:list math:add", "add", {"left": 2, "right": 5}, {"value": 7}),
    ("alternate.py", "tools:list math:multiply", "multiply", {"left": 3, "right": 4}, {"value": 12}),
], indirect=["server", "client"])
def test_authorized_calculation(server, client, name, arguments, expected):
    assert [tool["name"] for tool in client.tools()] == [name]
    result = client.call(name, arguments)["result"]
    assert not result["isError"]
    assert result["structuredContent"] == expected


@pytest.mark.parametrize("client", ["tools:list math:add"], indirect=True)
def test_public_contract(client):
    operation, = client.tools()
    assert operation["name"] == "add"
    assert operation["title"] == "Addition"
    assert operation["description"] == "Sum two integers."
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


def test_add_is_a_pure_rule():
    from calculation import add

    assert add(2, 5) == 7
    assert add(-2, 5) == 3


def test_call_without_credentials_is_rejected(server):
    import httpx

    url, _, _ = server
    response = httpx.post(
        url + "/mcp", trust_env=False, headers={"Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
              "params": {"name": "add", "arguments": {"left": 2, "right": 5}}},
    )
    assert response.status_code == 401
    assert response.json() == {"code": "invalid_credentials"}


@pytest.mark.parametrize("client", ["tools:list math:other"], indirect=True)
def test_missing_permission_blocks_discovery_and_direct_call(client):
    assert client.tools() == []
    response = client.call("add", {"left": 2, "right": 5})
    assert response["error"]["code"] == -32003


@pytest.mark.parametrize("client", ["tools:list math:add"], indirect=True)
def test_invalid_arguments_are_rejected_before_execution(client):
    response = client.call("add", {"left": "2", "right": 5})
    assert response["error"] == {"code": -32602, "message": "invalid_input"}


@pytest.mark.parametrize("client", ["tools:list math:add math:multiply"], indirect=True)
def test_available_but_unregistered_operation_is_inaccessible(client):
    assert [tool["name"] for tool in client.tools()] == ["add"]
    response = client.call("multiply", {"left": 2, "right": 5})
    assert response["error"]["code"] == -32003
