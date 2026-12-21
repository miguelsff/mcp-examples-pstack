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
    excluded = (
        "mcp_server/features/get_transactions/",
        "mcp_server/features/detect_duplicates/",
        "mcp_server/features/verify_payment/",
        "mcp_server/features/summarize_case/",
        "mcp_server/features/create_claim/",
        "mcp_server/shared/clients/bank_client.py",
        "mcp_server/shared/clients/payment_client.py",
        "mcp_server/shared/models/transaction.py",
        "mcp_server/shared/llm/",
    )
    with ZipFile(wheel) as archive:
        for member in archive.namelist():
            assert not member.startswith(excluded), f"El paquete conserva un recurso de la demo: {member}"
    return install_wheel(project, wheel)
