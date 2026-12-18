"""Resumen de movimientos provistos por el consumidor; no consulta otras tools."""

from __future__ import annotations

import json
from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp_server.application.transaction_summary import summarize_transactions
from mcp_server.domain.errors import InputValidationError
from mcp_server.infrastructure.bootstrap import Container
from pydantic import Field

from ._dto import (
    MAX_SUMMARY_BYTES,
    MAX_SUMMARY_MOVEMENTS,
    SummaryMovementDTO,
    movement_dto_to_domain,
    read_annotations,
)


def register_analysis_tools(server: MCPServer[Container]) -> None:
    @server.tool(
        name="summarize_transactions",
        description="Genera un resumen en lenguaje natural a partir de una lista de movimientos.",
        annotations=read_annotations(),
    )
    async def _summarize_transactions(
        movements: Annotated[
            list[SummaryMovementDTO],
            Field(
                max_length=MAX_SUMMARY_MOVEMENTS,
                description="Hasta 100 movimientos, 500 caracteres por descripción y 65536 bytes JSON UTF-8.",
            ),
        ],
        ctx: Context[Container],
    ) -> str:
        payload = json.dumps(
            [dto.model_dump(mode="json") for dto in movements],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        if len(payload) > MAX_SUMMARY_BYTES:
            raise InputValidationError("resumen demasiado grande")
        return await summarize_transactions(
            ctx.request_context.lifespan_context.summary_generator,
            [movement_dto_to_domain(dto) for dto in movements],
        )
