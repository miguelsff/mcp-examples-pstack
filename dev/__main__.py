import argparse
import ctypes
import os
import signal
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from .stack import LOOPBACK, check, launch


def wait_for_enter(stopped: Event) -> None:
    while data := os.read(sys.stdin.fileno(), 256):
        if b"\n" in data or b"\r" in data:
            stopped.set()
            return


def main() -> None:
    parser = argparse.ArgumentParser(description="Entorno local de pruebas")
    parser.add_argument("mode", choices=("demo",))
    parser.add_argument("--dynamic-ports", action="store_true", help="Pedir cuatro puertos libres")
    args = parser.parse_args()
    stopped = Event()
    # Git Bash puede transmitir a los hijos el indicador de ignorar Ctrl+C.
    ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
    for event in (signal.SIGINT, signal.SIGBREAK):
        signal.signal(event, lambda *_: stopped.set())

    with TemporaryDirectory(prefix="mcp-local-") as tmp, ExitStack() as stack:
        directory = Path(tmp)
        services, ports = launch(stack, directory, args.dynamic_ports)
        print(f"Cuentas: {directory / 'clientes.json'}")
        print(f"CAS: http://{LOOPBACK}:{ports['mocks']}/cas")
        print(f"Server: http://{LOOPBACK}:{ports['mcp-server']}/mcp")
        print(f"Gateway: http://{LOOPBACK}:{ports['mcp-gateway']}/tools")
        print(f"Chat: http://{LOOPBACK}:{ports['mcp-host']}/")
        print("Demo lista. Pulsa Intro o Ctrl+C para cerrar.", flush=True)
        Thread(target=wait_for_enter, args=(stopped,), daemon=True).start()
        while not stopped.wait(.25):
            check(services)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
