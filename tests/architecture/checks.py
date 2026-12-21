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
