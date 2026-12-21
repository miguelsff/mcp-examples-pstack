"""Ensayo desechable: la copia con un solo cálculo funciona como wheel instalada."""
from shutil import copyfile

import pytest

from checks import assert_calculation_access, assert_publication_cycle
from isolated import SERVER, launch_server, prepare_server
from wheel_install import install_calculation


@pytest.fixture(scope="module")
def server(tmp_path_factory, registry):
    root = tmp_path_factory.mktemp("adaptation")
    project = root / "project"
    key, gateway_token, env = prepare_server(project, registry)
    for name in ("pyproject.toml", "uv.lock"):
        copyfile(SERVER / name, project / name)

    python = install_calculation(project, root)

    # El proceso no tiene src/ ni el entorno de desarrollo en su ruta de importación.
    env["SERVER_CONFIG_DIR"] = str(project / "config")
    copyfile(project / "public.pem", root / "public.pem")
    with launch_server(root, key, gateway_token, env, python=python) as running:
        yield running


@pytest.mark.asyncio
async def test_suspend_installed_calculation_without_restarting(gateway, case):
    client = await assert_calculation_access(gateway, case)
    await assert_publication_cycle(gateway, client, case.name, case.arguments, case.expected)
