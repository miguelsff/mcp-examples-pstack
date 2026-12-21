"""Entrada del IDE. El servidor corre en el propio proceso del depurador."""
import argparse
import json
import os
from pathlib import Path

from .demo_config import local_environment
from .model_access import model_environment

REQUIRED = {"FRAUD_PUBLIC_KEY_FILE", "FRAUD_SERVER_MOCKS_TOKEN", "FRAUD_GATEWAY_SERVER_TOKEN"}
OPTIONAL = {"SERVER_CONFIG_DIR"}


def read_config(path: Path) -> dict[str, str]:
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not REQUIRED <= config.keys():
        raise ValueError
    for key, value in config.items():
        if not isinstance(value, str) or not value or "\0" in value:
            raise ValueError
        if key not in REQUIRED and key not in OPTIONAL:
            raise ValueError
    return config


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path, help="Ruta IDE anunciada por bash demo.sh dev")
    args = parser.parse_args()
    try:
        config = read_config(args.config)
    except (OSError, ValueError):
        parser.error("Inicia bash demo.sh dev y usa la ruta IDE de ese arranque.")
    os.environ.pop("SERVER_CONFIG_DIR", None)
    os.environ.update(config)
    try:
        environment = local_environment() | config | model_environment("server")
    except RuntimeError as error:
        parser.error(str(error))
    os.environ.clear()
    os.environ.update(environment)

    from mcp_server.server import main as serve

    serve()


if __name__ == "__main__":
    main()
