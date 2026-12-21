def assert_required_fields(schema, expected_types):
    assert schema["type"] == "object"
    assert sorted(schema["required"]) == sorted(expected_types)
    assert {field: prop["type"] for field, prop in schema["properties"].items()} == expected_types


def assert_public_metadata(operation, *, name, title, description, annotations):
    assert operation.keys() - {"_meta"} == {
        "name", "title", "description", "annotations", "inputSchema", "outputSchema",
    }
    assert operation.get("_meta", {}) in ({}, {"fastmcp": {"tags": []}})
    assert operation["name"] == name
    assert operation["title"] == title and title.strip()
    assert operation["description"] == description and description.strip()
    assert operation["annotations"] == annotations


def assert_public_contract(operation, case):
    assert_public_metadata(
        operation, name=case.name, title=case.title, description=case.description, annotations=case.annotations,
    )
    assert operation["inputSchema"]["additionalProperties"] is False
    assert_required_fields(operation["inputSchema"], case.input_types)
    assert_required_fields(operation["outputSchema"], case.output_types)


async def assert_call_blocked(session, name, arguments, forwarded):
    before = list(forwarded)
    denied = await session.call(name, arguments)
    assert denied["error"]["code"] == -32003
    assert forwarded == before


async def assert_inaccessible(gateway, client, case):
    assert await client.tools() == []
    await assert_call_blocked(client, case.name, case.arguments, gateway.forwarded)


async def assert_calculation_access(gateway, case):
    authorized = await gateway.connect(case.permissions["authorized"])
    denied = await gateway.connect(case.permissions["denied"])
    operation, = await authorized.tools()
    assert_public_contract(operation, case)
    answer = await authorized.call(case.name, case.arguments)
    assert not answer["result"]["isError"]
    assert answer["result"]["structuredContent"] == case.expected
    await assert_inaccessible(gateway, denied, case)
    return authorized


async def assert_publication_cycle(gateway, client, name, arguments, expected):
    original = gateway.publication.read_text(encoding="utf-8")
    gateway.publication.write_text(f"tools:\n  {name}: {{published: false}}\n", encoding="utf-8")
    assert await client.tools() == []
    await assert_call_blocked(client, name, arguments, gateway.forwarded)

    gateway.publication.write_text(original, encoding="utf-8")
    assert [tool["name"] for tool in await client.tools()] == [name]
    resumed = await client.call(name, arguments)
    assert not resumed["result"]["isError"]
    assert resumed["result"]["structuredContent"] == expected
