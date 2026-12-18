"""Contrato del SDK sin arrancar recursos. --check no escribe; --write actualiza."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from mcp_server.infrastructure.mcp.server import create_server

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "tools.v1.json"


async def contract() -> dict:
    tools = await create_server().list_tools()
    return {
        "contract_version": 1,
        "tools": [
            tool.model_dump(
                mode="json",
                by_alias=True,
                include={
                    "name",
                    "description",
                    "annotations",
                    "input_schema",
                    "output_schema",
                },
                exclude_none=True,
            )
            for tool in sorted(tools, key=lambda tool: tool.name)
        ],
    }


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--write", action="store_true")
    modes.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = await contract()
    if args.write:
        CONTRACT.parent.mkdir(parents=True, exist_ok=True)
        CONTRACT.write_text(
            json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print("Contrato actualizado.")
        return 0
    if (
        not CONTRACT.exists()
        or json.loads(CONTRACT.read_text(encoding="utf-8")) != data
    ):
        print("El contrato difiere. Revisar el cambio antes de ejecutar --write.")
        return 1
    print("Contrato v1 verificado: 7 tools.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
