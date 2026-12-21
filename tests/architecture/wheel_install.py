"""Instalación sin red del paquete del servidor en un entorno vacío."""
import os
import subprocess
import sys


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
