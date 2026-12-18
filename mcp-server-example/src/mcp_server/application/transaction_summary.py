"""Caso de uso para redactar un resumen en lenguaje natural de movimientos."""

from __future__ import annotations

from mcp_server.domain.models import Movement
from mcp_server.domain.ports import SummaryGeneratorPort

NO_MOVEMENTS_MESSAGE = "No hay movimientos en el periodo consultado."


async def summarize_transactions(
    summary_generator: SummaryGeneratorPort, movements: list[Movement]
) -> str:
    if not movements:
        return NO_MOVEMENTS_MESSAGE
    return await summary_generator.summarize(movements)
