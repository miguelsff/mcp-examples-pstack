"""Ensayo desechable: la copia con un solo cálculo funciona como wheel instalada."""
from pathlib import PurePosixPath
from shutil import copyfile
from zipfile import ZipFile

import pytest

from checks import assert_call_blocked, assert_public_contract
from isolated import SERVER, launch_server, prepare_server
from wheel_install import build_wheel, install_wheel


@pytest.fixture(scope="module")
def server(tmp_path_factory, registry):
    root = tmp_path_factory.mktemp("adaptation")
    project = root / "project"
    key, gateway_token, env = prepare_server(project, registry)
    for name in ("pyproject.toml", "uv.lock"):
        copyfile(SERVER / name, project / name)

    wheel = build_wheel(project, root)
    with ZipFile(wheel) as archive:
        excluded = {"features", "clients", "models", "llm", "prompt.md"}
        for member in archive.namelist():
            assert excluded.isdisjoint(PurePosixPath(member).parts), member
    python = install_wheel(project, wheel)

    # El proceso no tiene src/ ni el entorno de desarrollo en su ruta de importación.
    env["SERVER_CONFIG_DIR"] = str(project / "config")
    copyfile(project / "public.pem", root / "public.pem")
    with launch_server(root, key, gateway_token, env, python=python) as running:
        yield running


@pytest.mark.asyncio
async def test_suspend_installed_calculation_without_restarting(gateway, case):
    client = await gateway.connect(case.permissions["authorized"])
    denied = await gateway.connect(case.permissions["denied"])
    operation, = await client.tools()
    assert_public_contract(operation, case)
    result = await client.call(case.name, case.arguments)
    assert not result["result"]["isError"]
    assert result["result"]["structuredContent"] == case.expected
    assert await denied.tools() == []
    await assert_call_blocked(denied, case.name, case.arguments, gateway.forwarded)

    original = gateway.publication.read_text(encoding="utf-8")
    gateway.publication.write_text(f"tools:\n  {case.name}: {{published: false}}\n", encoding="utf-8")
    assert await client.tools() == []
    await assert_call_blocked(client, case.name, case.arguments, gateway.forwarded)

    gateway.publication.write_text(original, encoding="utf-8")
    assert [tool["name"] for tool in await client.tools()] == [case.name]
    resumed = await client.call(case.name, case.arguments)
    assert resumed["result"]["structuredContent"] == case.expected
