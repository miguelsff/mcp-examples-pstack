import argparse
import ctypes
import os
import signal
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from .stack import LOOPBACK, OPENAI_TARGETS, check, launch


def wait_for_enter(stopped: Event) -> None:
    while data := os.read(sys.stdin.fileno(), 256):
        if b"\n" in data or b"\r" in data:
            stopped.set()
            return


def main() -> None:
    parser = argparse.ArgumentParser(description="Entorno local de pruebas", allow_abbrev=False)
    parser.add_argument("mode", choices=("demo", "dev"))
    parser.add_argument("--dynamic-ports", action="store_true", help="Pedir cuatro puertos libres")
    parser.add_argument(
        "--openai", nargs="?", choices=tuple(OPENAI_TARGETS), const="both",
        help="Inyectar la clave propia del chat (host), del resumen (server) o de cada uno (both, por defecto). "
             "Cada application-connected.yaml decide si usa OpenAI. Puede generar cargos.",
    )
    args = parser.parse_args()
    stopped = Event()
    # Git Bash puede transmitir a los hijos el indicador de ignorar Ctrl+C.
    ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
    for event in (signal.SIGINT, signal.SIGBREAK):
        signal.signal(event, lambda *_: stopped.set())

    with TemporaryDirectory(prefix="mcp-local-") as tmp, ExitStack() as stack:
        directory = Path(tmp)
        server_config = directory / "server.json" if args.mode == "dev" else None
        services, ports = launch(
            stack, directory, args.dynamic_ports, server_config=server_config, openai=args.openai,
        )
        if args.openai:
            print(f"Perfil connected ({args.openai}). El YAML elige el proveedor. Las llamadas pueden generar cargos.")
        print(f"Cuentas: {directory / 'clientes.json'}")
        print(f"CAS: http://{LOOPBACK}:{ports['mocks']}/cas")
        print(f"Server: http://{LOOPBACK}:{ports['mcp-server']}/mcp")
        print(f"Gateway: http://{LOOPBACK}:{ports['mcp-gateway']}/tools")
        print(f"Chat: http://{LOOPBACK}:{ports['mcp-host']}/")
        if server_config:
            print(f"IDE: {server_config}")
            print("Entorno listo. Inicia el servidor desde el IDE con el módulo dev.server y la ruta de IDE.")
        else:
            print("Demo lista.")
        print("Pulsa Intro o Ctrl+C para cerrar.", flush=True)
        Thread(target=wait_for_enter, args=(stopped,), daemon=True).start()
        while not stopped.wait(.25):
            check(services)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
