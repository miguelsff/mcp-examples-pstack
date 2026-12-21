from pathlib import Path

import pytest


@pytest.mark.parametrize("component", ["mcp-server", "mcp-host", "mcp-gateway"])
def test_one_settings_module_per_component(component):
    source = Path(__file__).resolve().parents[2] / component / "src"
    expected = f"{component.replace('-', '_')}/settings.py"
    modules = sorted(path.relative_to(source).as_posix() for path in source.rglob("settings.py"))

    assert modules == [expected], (
        f"Define las secciones de configuración en {component}/src/{expected}. "
        f"Se encontraron {modules}."
    )
