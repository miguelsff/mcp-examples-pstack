def assert_required_fields(schema, expected_types):
    assert schema["type"] == "object"
    assert sorted(schema["required"]) == sorted(expected_types)
    assert {field: prop["type"] for field, prop in schema["properties"].items()} == expected_types


def assert_public_contract(operation, case):
    assert operation["name"] == case.name
    assert operation["title"] == case.title
    assert operation["description"] == case.description
    assert operation["annotations"] == case.annotations
    assert "scope" not in operation
    assert operation["inputSchema"]["additionalProperties"] is False
    assert_required_fields(operation["inputSchema"], case.input_types)
    assert_required_fields(operation["outputSchema"], case.output_types)
