"""Prepara las variables de cada servicio para demo.sh."""
import argparse
import json
import os
import socket
import sys
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path

from .model_access import model_environment, settings_module

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "dev/fixtures"


def configure(
    *, keys: tuple[str, str], server_in_ide: bool = False,
    credential: Callable[[str], str | None] = os.getenv,
) -> dict[str, dict[str, str]]:
    host_env = model_environment("host", credential)
    server_env = {} if server_in_ide else model_environment("server", credential)
    private, public = keys
    environments = {
        "mocks": {
            "FRAUD_PRIVATE_KEY_FILE": private,
            "FRAUD_CUSTOMER_A_PASSWORD": "demo-a",
            "FRAUD_CUSTOMER_B_PASSWORD": "demo-b",
        },
        "mcp-server": {"FRAUD_PUBLIC_KEY_FILE": public, **server_env},
        "mcp-gateway": {"FRAUD_PUBLIC_KEY_FILE": public},
        "mcp-host": host_env,
    }
    for source, target in (
        ("mcp-host", "mocks"), ("mcp-server", "mocks"), ("mcp-gateway", "mocks"),
        ("mcp-host", "mcp-gateway"), ("mcp-gateway", "mcp-server"),
    ):
        link = f"{source.removeprefix('mcp-')}-{target.removeprefix('mcp-')}"
        key = f"FRAUD_{link.upper().replace('-', '_')}_TOKEN"
        environments[source][key] = environments[target][key] = f"demo-{link}"
    return environments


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


def local_listeners() -> dict[str, tuple[str, int, str]]:
    listeners = {"mocks": ("127.0.0.1", 8300, "/cas")}
    for component in ("server", "gateway", "host"):
        with settings_module(component) as settings:
            http = settings.load_local_settings().http
        listeners[f"mcp-{component}"] = (http.host, http.port, getattr(http, "path", "/"))
    return listeners


def check_ports(listeners: dict[str, tuple[str, int, str]]) -> None:
    with ExitStack() as sockets:
        for name, (host, port, _) in listeners.items():
            try:
                for family, kind, protocol, _, address in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
                    reservation = sockets.enter_context(socket.socket(family, kind, protocol))
                    reservation.bind(address)
                    reservation.listen()
            except OSError as error:
                raise RuntimeError(f"{name}: puerto {port} no disponible en {host}.") from error


def existing_key(variable: str, filename: str) -> str:
    path = Path(os.environ.get(variable, FIXTURES / filename)).resolve()
    if not path.is_file():
        raise RuntimeError(f"Falta el PEM de {variable}: {path}")
    return str(path)


def request_credential(variable: str) -> str:
    print(variable, end="\0", flush=True)
    return sys.stdin.readline().removesuffix("\n")


def main() -> None:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--ide", type=Path, help="Ruta temporal para la configuración del IDE")
    args = parser.parse_args()
    keys = (
        existing_key("FRAUD_PRIVATE_KEY_FILE", "cas-private.pem"),
        existing_key("FRAUD_PUBLIC_KEY_FILE", "cas-public.pem"),
    )
    listeners = local_listeners()
    check_ports(listeners)
    environments = configure(keys=keys, server_in_ide=args.ide is not None, credential=request_credential)

    if args.ide:
        server_env = environments["mcp-server"]
        if "SERVER_CONFIG_DIR" in os.environ:
            server_env["SERVER_CONFIG_DIR"] = os.environ["SERVER_CONFIG_DIR"]
        args.ide.write_text(json.dumps(server_env), encoding="utf-8")

    # El primer campo vacío cierra las solicitudes de credenciales.
    fields = [""]
    for name, settings in environments.items():
        host, port, path = listeners[name]
        url_host = f"[{host}]" if ":" in host else host
        fields.extend((name, host, str(port), f"http://{url_host}:{port}{path}"))
        if name != "mcp-server" or not args.ide:
            fields.extend(f"{key}={value}" for key, value in (local_environment() | settings).items())
        fields.append("")
    sys.stdout.buffer.write(("\0".join(fields) + "\0").encode("utf-8"))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as error:
        sys.exit(str(error))
