"""Prueba en bloque todas las tools del MCP server contra los mocks reales (no fakes).

Requiere que los mocks estén corriendo antes (uv run scripts/run_mocks.py).

Uso: uv run scripts/probe_mcp_tools.py
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

import httpx
from mcp import Client
from mcp_server.infrastructure.config.settings import Settings
from mcp_server.infrastructure.mcp.server import create_server

EXPECTED_TOOLS = {
    "get_customer_accounts",
    "get_account_balance",
    "get_account_transactions",
    "get_customer_cards",
    "get_card_status",
    "calculate_installment",
    "summarize_transactions",
}


def _check_mocks_up(settings: Settings) -> list[str]:
    """Devuelve la lista de base URLs no alcanzables."""
    unreachable: list[str] = []
    for url in (
        settings.accounts_api_base_url,
        settings.cards_api_base_url,
        settings.llm_base_url,
    ):
        try:
            httpx.get(url, timeout=2.0)
        except httpx.HTTPError:
            unreachable.append(url)
    return unreachable


class Results:
    def __init__(self) -> None:
        self.passed = 0
        self.failed: list[str] = []

    def record(self, name: str, ok: bool, detail: Any) -> None:
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name}: {detail}")
        if ok:
            self.passed += 1
        else:
            self.failed.append(name)


async def main() -> int:
    settings = Settings()
    unreachable = _check_mocks_up(settings)
    if unreachable:
        print("No se pudo contactar los siguientes mocks:")
        for url in unreachable:
            print(f"  - {url}")
        print("Ejecuta primero: uv run scripts/run_mocks.py")
        return 1

    results = Results()

    async with Client(create_server(settings)) as client:
        tools = await client.list_tools()
        found = {tool.name for tool in tools.tools}
        results.record(
            "list_tools",
            found == EXPECTED_TOOLS,
            f"encontradas={sorted(found)}",
        )

        result = await client.call_tool(
            "get_customer_accounts", {"customer_id": "CUST-0001"}
        )
        results.record(
            "get_customer_accounts", not result.is_error, result.structured_content
        )

        result = await client.call_tool(
            "get_account_balance", {"account_id": "ACC-0001"}
        )
        results.record(
            "get_account_balance", not result.is_error, result.structured_content
        )

        result = await client.call_tool(
            "get_account_transactions", {"account_id": "ACC-0001"}
        )
        results.record(
            "get_account_transactions", not result.is_error, result.structured_content
        )
        movements = result.structured_content["result"] if not result.is_error else []

        result = await client.call_tool(
            "get_customer_cards", {"customer_id": "CUST-0001"}
        )
        results.record(
            "get_customer_cards", not result.is_error, result.structured_content
        )

        result = await client.call_tool("get_card_status", {"card_id": "CARD-0001"})
        results.record(
            "get_card_status", not result.is_error, result.structured_content
        )

        result = await client.call_tool(
            "calculate_installment",
            {"capital": "1000", "tasa": "0.02", "plazo": 12},
        )
        results.record(
            "calculate_installment", not result.is_error, result.structured_content
        )

        result = await client.call_tool(
            "summarize_transactions", {"movements": movements}
        )
        results.record(
            "summarize_transactions", not result.is_error, result.structured_content
        )

        result = await client.call_tool(
            "get_customer_accounts", {"customer_id": "CUST-9999"}
        )
        results.record(
            "get_customer_accounts (cliente inexistente, se espera error)",
            result.is_error,
            result.structured_content,
        )

    print(f"\n{results.passed} pasaron, {len(results.failed)} fallaron.")
    if results.failed:
        print("Fallos:", ", ".join(results.failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
