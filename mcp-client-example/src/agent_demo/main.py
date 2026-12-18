"""Demo runnable: conecta al mcp-server-example y ejecuta un flujo completo de ejemplo.

No usa un Agent conversacional: el mock LLM del servidor no soporta function-calling,
así que las tools se invocan explícitamente a través de `MCPStreamableHTTPTool`.
"""

from __future__ import annotations

import asyncio
import sys

from mcp_client.application.banking import (
    build_installment_quote,
    get_account_overview,
    get_card_overview,
    summarize_account_movements,
)
from mcp_client.bootstrap import build_tools_client
from mcp_client.infrastructure.config.settings import Settings


async def main() -> int:
    settings = Settings()
    client = build_tools_client(settings)

    async with client:
        tool_names = await client.list_tool_names()
        print(f"Tools disponibles: {sorted(tool_names)}")

        account_overview = await get_account_overview(client, settings.demo_customer_id)
        print(f"\nCuentas de {settings.demo_customer_id}: {account_overview.accounts}")
        print(f"Saldo de la cuenta principal: {account_overview.primary_balance}")
        print(
            f"Movimientos de la cuenta principal: {account_overview.recent_movements}"
        )

        card_overview = await get_card_overview(client, settings.demo_customer_id)
        print(f"\nTarjetas de {settings.demo_customer_id}: {card_overview.cards}")
        print(f"Estado de la tarjeta principal: {card_overview.primary_status}")

        quote = await build_installment_quote(client, "1000", "0.02", 12)
        print(f"\nCuota de ejemplo (capital=1000, tasa=0.02, plazo=12): {quote}")

        if account_overview.recent_movements:
            summary = await summarize_account_movements(
                client, account_overview.recent_movements
            )
            print(f"\nResumen de movimientos: {summary}")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
