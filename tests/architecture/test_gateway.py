import pytest
import yaml

from checks import assert_public_contract


@pytest.mark.asyncio
async def test_published_calculation_requires_permission(gateway, case):
    authorized = await gateway.connect(case.permissions["authorized"])
    denied = await gateway.connect(case.permissions["denied"])
    operation, = await authorized.tools()
    assert_public_contract(operation, case)
    answer = await authorized.call(case.name, case.arguments)
    assert not answer["result"]["isError"]
    assert answer["result"]["structuredContent"] == case.expected
    await assert_inaccessible(gateway, denied, case)


@pytest.mark.asyncio
async def test_gateway_exposes_only_the_registered_contract(gateway, case):
    client = await gateway.connect(case.permissions["both"])
    operation, = await client.tools()
    assert_public_contract(operation, case)
    unknown = await client.call(*case.unregistered)
    assert unknown["error"]["code"] == -32003


@pytest.mark.asyncio
async def test_gateway_rejects_missing_credentials_before_forwarding(gateway, case):
    client = await gateway.connect(case.permissions["authorized"])
    del client.headers["Authorization"]
    before = list(gateway.forwarded)
    discovery = await client.rpc("tools/list")
    call = await client.rpc("tools/call", name=case.name, arguments=case.arguments)
    for response in (discovery, call):
        assert response.status_code == 401
        assert response.json() == {"code": "invalid_credentials"}
    assert gateway.forwarded == before


async def assert_inaccessible(gateway, client, case):
    assert await client.tools() == []
    before = list(gateway.forwarded)
    result = await client.call(case.name, case.arguments)
    assert result["error"]["code"] == -32003
    assert gateway.forwarded == before


MISSING_RULE = [None, "{}", "tools: {}", "tools: {TOOL: {}}"]


def replace_config(path, document, name):
    if document is None:
        path.unlink()
    else:
        path.write_text(document.replace("TOOL", name), encoding="utf-8")


@pytest.mark.asyncio
@pytest.mark.parametrize("publication", MISSING_RULE + [
    "tools: {TOOL: {published: false}}",
    "tools: {TOOL: {published: 1}}",
    "tools: {TOOL: {published: 'true'}}",
    "tools: {TOOL: {published: yes}}",
    "tools: {TOOL: {published: on}}",
])
async def test_only_explicit_publication_enables_discovery_and_direct_calls(gateway, case, publication):
    authorized = await gateway.connect(case.permissions["authorized"])
    denied = await gateway.connect(case.permissions["denied"])
    assert [tool["name"] for tool in await authorized.tools()] == [case.name]
    replace_config(gateway.publication, publication, case.name)
    for client in (authorized, denied):
        await assert_inaccessible(gateway, client, case)


@pytest.mark.asyncio
@pytest.mark.parametrize("policy", MISSING_RULE)
async def test_opa_revocation_after_discovery_stops_calls_until_restored(gateway, case, policy):
    client = await gateway.connect(case.permissions["authorized"])
    assert [tool["name"] for tool in await client.tools()] == [case.name]
    original = gateway.policies.read_text(encoding="utf-8")
    replace_config(gateway.policies, policy, case.name)
    before = list(gateway.forwarded)
    answer = await client.call(case.name, case.arguments)
    assert answer["error"]["code"] == -32003
    assert gateway.forwarded == before
    assert await client.tools() == []
    gateway.policies.write_text(original, encoding="utf-8")
    assert [tool["name"] for tool in await client.tools()] == [case.name]
    answer = await client.call(case.name, case.arguments)
    assert answer["result"]["structuredContent"] == case.expected


@pytest.mark.asyncio
@pytest.mark.parametrize("dimension,denied", [
    ("roles", "other"), ("applications", "inspector"), ("environments", "local"),
])
async def test_opa_requires_explicit_role_application_and_environment(gateway, case, dimension, denied):
    client = await gateway.connect(case.permissions["authorized"])
    policy = yaml.safe_load(gateway.policies.read_text(encoding="utf-8"))
    for replacement in ([denied], []):
        policy["tools"][case.name][dimension] = replacement
        gateway.policies.write_text(yaml.safe_dump(policy), encoding="utf-8")
        await assert_inaccessible(gateway, client, case)
