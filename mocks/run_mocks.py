"""Tres APIs HTTP sintéticas. Ctrl+C cancela el grupo completo."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager

import uvicorn
from mock_accounts_api import app as accounts_app
from mock_cards_api import app as cards_app
from mock_foundry import app as llm_app


class MockServer(uvicorn.Server):
    @contextmanager
    def capture_signals(self):
        # asyncio.run administra Ctrl+C una sola vez para los tres servidores.
        yield


async def main(args: argparse.Namespace) -> None:
    servers = [
        MockServer(uvicorn.Config(app, host=args.host, port=port, log_level="warning"))
        for app, port in (
            (accounts_app, args.accounts_port),
            (cards_app, args.cards_port),
            (llm_app, args.llm_port),
        )
    ]
    print(
        f"Mocks: cuentas={args.accounts_port}, tarjetas={args.cards_port}, LLM={args.llm_port}",
        flush=True,
    )
    async with asyncio.TaskGroup() as tasks:
        for server in servers:
            tasks.create_task(server.serve())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--accounts-port", type=int, default=8001)
    parser.add_argument("--cards-port", type=int, default=8002)
    parser.add_argument("--llm-port", type=int, default=8003)
    try:
        asyncio.run(main(parser.parse_args()))
    except KeyboardInterrupt:
        pass
