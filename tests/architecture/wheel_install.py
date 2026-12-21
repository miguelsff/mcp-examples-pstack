"""Instalación sin red del paquete del servidor en un entorno vacío."""
import os
import subprocess
import sys
from zipfile import ZipFile


def build_wheel(project, destination):
    subprocess.run(["uv", "--offline", "build", "--wheel", project, "--out-dir", destination],
                   cwd=destination, check=True)
    wheel, = destination.glob("*.whl")
    return wheel


def install_wheel(project, wheel):
    root = wheel.parent

    def uv(*args):
        subprocess.run(["uv", "--offline", "--quiet", *args], cwd=root, check=True)

    uv("export", "--project", project, "--locked", "--no-dev", "--no-emit-project",
       "--output-file", root / "runtime.txt")
    uv("venv", "--python", sys.executable, ".venv")
    python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    uv("pip", "sync", "--python", python, "runtime.txt")
    uv("pip", "install", "--python", python, wheel)
    uv("pip", "check", "--python", python)
    return python


def install_calculation(project, root):
    wheel = build_wheel(project, root)
    # La suite común instala sus reglas en la raíz. Solo la copia de la guía usa features/.
    addition = {
        f"mcp_server/features/add/{name}.py"
        for name in ("calculation", "schemas", "handler", "tool")
    }
    excluded = (
        "mcp_server/features/",
        "mcp_server/shared/clients/",
        "mcp_server/shared/models/",
        "mcp_server/shared/llm/",
    )
    with ZipFile(wheel) as archive:
        for member in archive.namelist():
            if member.endswith("/") or member in addition:
                continue
            assert not member.startswith(excluded), f"Recurso no previsto en la wheel de cálculo: {member}"
    return install_wheel(project, wheel)
