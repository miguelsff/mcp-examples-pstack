"""Configuración efímera y procesos de la demo local."""
import json
import os
import re
import socket
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path
from secrets import token_urlsafe

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


ROOT = Path(__file__).resolve().parents[1]
LOOPBACK = "127.0.0.1"
PORTS = {"mocks": 8300, "mcp-server": 8200, "mcp-gateway": 8100, "mcp-host": 8000}
OPENAI_TARGETS = {"host": ("host",), "server": ("server",), "both": ("host", "server")}


def write_keys(directory: Path) -> tuple[str, str]:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_path = directory / "cas-private.pem"
    public_path = directory / "cas-public.pem"
    private_path.write_bytes(private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    ))
    public_path.write_bytes(private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    return str(private_path), str(public_path)


def configure(directory: Path, ports: dict[str, int], *, openai: str | None = None) -> dict[str, dict[str, str]]:
    private, public = write_keys(directory)
    accounts = {"cliente-a": token_urlsafe(16), "cliente-b": token_urlsafe(16)}
    (directory / "clientes.json").write_text(json.dumps(accounts, indent=2), encoding="utf-8")
    environments = {
        "mocks": {
            "FRAUD_PRIVATE_KEY_FILE": private,
            "FRAUD_CUSTOMER_A_PASSWORD": accounts["cliente-a"],
            "FRAUD_CUSTOMER_B_PASSWORD": accounts["cliente-b"],
        },
        "mcp-server": {"FRAUD_PUBLIC_KEY_FILE": public},
        "mcp-gateway": {"FRAUD_PUBLIC_KEY_FILE": public},
        "mcp-host": {},
    }
    for source, target in (
        ("mcp-host", "mocks"), ("mcp-server", "mocks"), ("mcp-gateway", "mocks"),
        ("mcp-host", "mcp-gateway"), ("mcp-gateway", "mcp-server"),
    ):
        link = f"{source.removeprefix('mcp-')}_{target.removeprefix('mcp-')}".upper()
        key = f"FRAUD_{link}_TOKEN"
        environments[source][key] = environments[target][key] = token_urlsafe()
    if openai:
        enable_openai(environments, openai)
    if ports == PORTS:
        return environments

    mocks = f"http://{LOOPBACK}:{ports['mocks']}"
    gateway = f"http://{LOOPBACK}:{ports['mcp-gateway']}/tools"
    server = f"http://{LOOPBACK}:{ports['mcp-server']}/mcp"
    environments["mocks"].update(FRAUD_MOCKS_PORT=str(ports["mocks"]), FRAUD_MCP_AUDIENCE=gateway)
    environments["mcp-server"].update(
        SERVER_HTTP__PORT=str(ports["mcp-server"]), FRAUD_MCP_AUDIENCE=gateway,
        SERVER_SECURITY__CAS_URL=mocks + "/cas", SERVER_CLIENTS__BANK_URL=mocks + "/bank",
        SERVER_CLIENTS__PAYMENT_URL=mocks + "/payments", SERVER_LLM__MOCK_URL=mocks + "/foundry",
    )
    environments["mcp-gateway"].update(
        GATEWAY_HTTP__PORT=str(ports["mcp-gateway"]), FRAUD_MCP_AUDIENCE=gateway,
        GATEWAY_SECURITY__CAS_URL=mocks + "/cas", GATEWAY_SECURITY__OPA_URL=mocks + "/opa",
        GATEWAY_PROXY__SERVER_URL=server,
    )
    environments["mcp-host"].update(
        HOST_HTTP__PORT=str(ports["mcp-host"]), HOST_SECURITY__CAS_URL=mocks + "/cas",
        HOST_MCP__GATEWAY_URL=gateway, HOST_LLM__MOCK_URL=mocks + "/foundry",
    )
    return environments


def enable_openai(environments: dict[str, dict[str, str]], selection: str) -> None:
    from dotenv import dotenv_values

    if selection not in OPENAI_TARGETS:
        raise ValueError("Destino no permitido para --openai.")
    key = os.environ.get("OPENAI_API_KEY")
    if key is None:
        try:
            key = dotenv_values(ROOT / ".env", encoding="utf-8-sig", interpolate=False).get("OPENAI_API_KEY")
        except (UnicodeError, OSError):
            raise RuntimeError("No se pudo leer .env. Verifica los permisos y la codificación UTF-8.") from None
    if not key or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", key) or "..." in key:
        raise RuntimeError("Define la clave completa OPENAI_API_KEY en .env o en el entorno antes de usar --openai.")
    for target in OPENAI_TARGETS[selection]:
        prefix = target.upper()
        environments[f"mcp-{target}"].update({
            "APP_PROFILE": "connected",
            f"{prefix}_LLM__PROVIDER": "openai",
            f"{prefix}_SECURITY__ALLOWED_HOSTS": '["api.openai.com"]',
            "OPENAI_API_KEY": key,
        })


def local_environment() -> dict[str, str]:
    base = {
        key: value for key, value in os.environ.items()
        if key.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE",
                           "LOCALAPPDATA", "APPDATA", "COMSPEC", "PATHEXT"}
    }
    base.update(
        APP_PROFILE="local", PYTHONPATH="src", PYTHONUTF8="1", NO_PROXY="*",
        FASTMCP_ENABLE_RICH_LOGGING="false", FASTMCP_CHECK_FOR_UPDATES="off", OTEL_SDK_DISABLED="true",
    )
    return base


def start(stack: ExitStack, name: str, env: dict[str, str]) -> subprocess.Popen:
    project = ROOT / name
    python = project / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise RuntimeError(f"Prepara {name} con uv sync --locked --project {name}")
    entry = {
        "mocks": "main", "mcp-server": "mcp_server.server",
        "mcp-gateway": "mcp_gateway.main", "mcp-host": "mcp_host.main",
    }
    process = subprocess.Popen(
        [python, "-m", entry[name]], cwd=project, env=local_environment() | env,
        stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    stack.callback(stop, process)
    return process


def stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def check(processes: dict[str, subprocess.Popen]) -> None:
    for name, process in processes.items():
        if process.poll() is not None:
            raise RuntimeError(f"{name} se detuvo (código {process.returncode})")


def launch(
    stack: ExitStack, directory: Path, dynamic: bool, *, server_config: Path | None = None,
    openai: str | None = None,
) -> tuple[dict[str, subprocess.Popen], dict[str, int]]:
    if openai and server_config is not None:
        raise RuntimeError("--openai solo está disponible en el modo demo.")
    reservations = {name: stack.enter_context(socket.socket()) for name in PORTS}
    for name, reservation in reservations.items():
        try:
            reservation.bind((LOOPBACK, 0 if dynamic else PORTS[name]))
        except OSError as error:
            if dynamic:
                raise
            raise RuntimeError(
                f"{name}: puerto {PORTS[name]} no disponible. Prueba con --dynamic-ports."
            ) from error
    ports = {name: sock.getsockname()[1] for name, sock in reservations.items()}
    services = {}
    for name, env in configure(directory, ports, openai=openai).items():
        reservations[name].close()
        if name == "mcp-server" and server_config:
            server_config.write_text(json.dumps(env), encoding="utf-8")
        else:
            services[name] = start(stack, name, env)
    deadline = time.monotonic() + 45
    for name in services:
        port = ports[name]
        while True:
            check(services)
            with socket.socket() as probe:
                probe.settimeout(.15)
                if probe.connect_ex((LOOPBACK, port)) == 0:
                    break
            if time.monotonic() >= deadline:
                raise TimeoutError(f"{name} no inició en el puerto {port}")
    return services, ports
