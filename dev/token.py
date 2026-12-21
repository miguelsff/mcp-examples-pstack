"""Obtiene una credencial efímera de MCP Inspector, sin pasar por el Host."""
import argparse
import re
import sys
import warnings
from getpass import GetPassWarning, getpass

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", required=True, choices=("A", "B"))
    parser.add_argument("--cas-port", type=int, default=8300, help="Puerto del CAS en 127.0.0.1")
    args = parser.parse_args()
    if not 1 <= args.cas_port <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535")
    user = "cliente-" + args.client.lower()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass(f"Contraseña local de {user}: ") if sys.stdin.isatty() else input()
        response = httpx.post(
            f"http://127.0.0.1:{args.cas_port}/cas/inspector",
            json={"username": user, "password": password},
            trust_env=False, follow_redirects=False, timeout=5,
        )
        response.raise_for_status()
        token = response.json()["access_token"]
        if not re.fullmatch(r"[\w-]+\.[\w-]+\.[\w-]+", token, re.ASCII):
            raise ValueError
    except (httpx.HTTPError, ValueError, KeyError, TypeError, EOFError, GetPassWarning):
        sys.exit("No se obtuvo la credencial. Comprueba el CAS local, el puerto y la cuenta.")
    print(token)


if __name__ == "__main__":
    main()
