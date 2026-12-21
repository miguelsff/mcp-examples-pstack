"""Solo tras adaptar la copia del lector: pytest tests/architecture/check_adapted.py."""
from shutil import copyfile

import pytest

from checks import assert_call_blocked, assert_publication_cycle
from isolated import SERVER, credentials, launch_server
from wheel_install import install_calculation


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp("reader")
    python = install_calculation(SERVER, root)
    key, gateway_token, env = credentials(root)
    env.update(APP_PROFILE="local", SERVER_CONFIG_DIR=str(SERVER / "config"))
    with launch_server(root, key, gateway_token, env, python=python) as running:
        yield running


@pytest.mark.asyncio
async def test_readers_installed_sum(gateway):
    copyfile(SERVER.parent / "mcp-gateway/config/publication.yaml", gateway.publication)
    copyfile(SERVER.parent / "mocks/opa/access.yaml", gateway.policies)
    a = await gateway.connect("tools:list math:add", role="customer_claims")
    assert [item["name"] for item in await a.tools()] == ["add"]
    arguments = {"left": 2, "right": 5}
    response = await a.call("add", arguments)
    assert not response["result"]["isError"]
    assert response["result"]["structuredContent"] == {"value": 7}
    # Con alcance válido, solo la política de rol puede excluir a B.
    for scopes in ("tools:list", "tools:list math:add"):
        b = await gateway.connect(scopes, role="customer_read")
        assert await b.tools() == []
        await assert_call_blocked(b, "add", arguments, gateway.forwarded)
    await assert_publication_cycle(gateway, a, "add", arguments, {"value": 7})

    del a.headers["Authorization"]
    unauthorized = await a.rpc("tools/call", name="add", arguments=arguments)
    assert unauthorized.status_code == 401
