"""Flujo completo: tres procesos/entornos de mocks, servidor y consumidor real."""

import os
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]


def python_for(project):
    suffix = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    path = ROOT / project / ".venv" / suffix
    assert path.is_file(), f"Instalar primero el proyecto {project}"
    return str(path)


def available_ports():
    # Reservar los cuatro simultáneamente evita duplicar puertos al seleccionarlos.
    with ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(4)]
        for probe in sockets:
            probe.bind(("127.0.0.1", 0))
        return [probe.getsockname()[1] for probe in sockets]


def wait_ready(port, process, log_path):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError(log_path.read_text(encoding="utf-8", errors="replace"))
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise AssertionError(f"Timeout de arranque para puerto {port}")


def test_real_client_server_and_shared_mocks(tmp_path):
    accounts, cards, llm, mcp = available_ports()
    env = os.environ | {
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        "MCP_HOST": "127.0.0.1",
        "MCP_PORT": str(mcp),
        "MCP_ACCOUNTS_API_BASE_URL": f"http://127.0.0.1:{accounts}",
        "MCP_CARDS_API_BASE_URL": f"http://127.0.0.1:{cards}",
        "MCP_LLM_BASE_URL": f"http://127.0.0.1:{llm}/v1",
        "MCP_LLM_API_KEY": "local-dev",
        "MCP_LLM_MODEL": "mock-gpt",
        "MCP_SERVER_URL": f"http://127.0.0.1:{mcp}/mcp",
        "MCP_DEMO_CUSTOMER_ID": "CUST-0001",
    }
    processes = []
    with ExitStack() as stack:

        def launch(name, command, cwd):
            log_path = tmp_path / f"{name}.log"
            log = stack.enter_context(log_path.open("w", encoding="utf-8"))
            process = subprocess.Popen(
                command,
                cwd=cwd,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            processes.append(process)
            return process, log_path

        try:
            mocks, mock_log = launch(
                "mocks",
                [
                    python_for("mocks"),
                    "run_mocks.py",
                    "--accounts-port",
                    str(accounts),
                    "--cards-port",
                    str(cards),
                    "--llm-port",
                    str(llm),
                ],
                ROOT / "mocks",
            )
            for port in (accounts, cards, llm):
                wait_ready(port, mocks, mock_log)
            server, server_log = launch(
                "server",
                [
                    python_for("mcp-server-example"),
                    "scripts/run_server.py",
                ],
                ROOT / "mcp-server-example",
            )
            wait_ready(mcp, server, server_log)
            demo = subprocess.run(
                [sys.executable, "scripts/run_demo.py"],
                cwd=ROOT / "mcp-client-example",
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=25,
                check=False,
            )
            assert demo.returncode == 0, demo.stdout + demo.stderr
            for value in (
                "CUST-0001",
                "ACC-0001",
                "CARD-0001",
                "94.56",
                "Resumen generado",
            ):
                assert value in demo.stdout
            assert "summarize_transactions" in demo.stdout
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
