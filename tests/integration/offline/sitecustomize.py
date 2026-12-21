"""Guardia de prueba, instalada solo en los procesos Python de esta ejecución."""
import os
import socket
import sys
from pathlib import Path


def install(directory):
    journal = Path(directory) / f"{os.getpid()}.net"

    direct = os.environ.get("DEMO_TEST_DIRECT") == "1"
    for name in os.environ:
        if name.endswith(("OPENAI_API_KEY", "FOUNDRY_ACCESS_TOKEN")):
            with (Path(directory) / "key-recipients.txt").open("a", encoding="ascii") as log:
                print(Path.cwd().name, name, file=log)
        if direct and name in ("FRAUD_PRIVATE_KEY_FILE", "FRAUD_PUBLIC_KEY_FILE"):
            with (Path(directory) / "pem-consumers.txt").open("a", encoding="ascii") as log:
                print(Path.cwd().name, name, Path(os.environ[name]).name, file=log)

    def record(line):
        with journal.open("a", encoding="ascii") as stream:
            print(line, file=stream)

    def allow(host):
        if host not in ("127.0.0.1", b"127.0.0.1"):
            record("blocked")
            raise PermissionError("Solo se permite 127.0.0.1 en la prueba de demo")

    def connect(address, transport="socket"):
        allow(address[0])
        record(f"{transport} 127.0.0.1:{address[1]}")

    def audit(event, args):
        if event == "subprocess.Popen" and args[3] is not None:
            env = args[3]
            for name in env:
                if name.endswith(("OPENAI_API_KEY", "FOUNDRY_ACCESS_TOKEN")):
                    with (Path(directory) / "key-recipients.txt").open("a", encoding="ascii") as log:
                        print(Path(args[2]).name, name, file=log)
            env["DEMO_TEST_AUDIT"] = directory
            env["PYTHONPATH"] = os.pathsep.join((str(Path(__file__).parent), env.get("PYTHONPATH", "")))
        elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
            allow(args[0])
        elif event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
            connect(args[1])
        elif event == "socket.getnameinfo":
            allow(args[0][0])

    sys.addaudithook(audit)
    if sys.platform == "win32":
        # ConnectEx y WSASendTo de asyncio no pasan por socket.connect/sendto.
        from asyncio.windows_events import IocpProactor
        from unittest.mock import patch

        # En Windows, socketpair crea una conexión TCP local para despertar el bucle.
        original_pair = socket.socketpair

        def socketpair(*args, **kwargs):
            reader, writer = original_pair(*args, **kwargs)
            connect(reader.getsockname(), "pair")
            return reader, writer

        patch.object(socket, "socketpair", socketpair).start()
        original_connect = IocpProactor.connect
        original_sendto = IocpProactor.sendto

        def guarded_connect(self, conn, address):
            connect(address, "tcp")
            return original_connect(self, conn, address)

        def guarded_sendto(self, conn, buf, flags=0, addr=None):
            if addr is not None:
                connect(addr)
            return original_sendto(self, conn, buf, flags, addr)

        patch.object(IocpProactor, "connect", guarded_connect).start()
        patch.object(IocpProactor, "sendto", guarded_sendto).start()
    record("ready")


if "DEMO_TEST_AUDIT" in os.environ:
    install(os.environ["DEMO_TEST_AUDIT"])
