"""Tools de tarjetas y cálculo local; sin SDKs de proveedores ni reglas duplicadas."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp_server.application.cards import get_card_status, get_customer_cards
from mcp_server.application.installment import calculate_installment
from mcp_server.infrastructure.bootstrap import Container
from pydantic import Field

from ._dto import CardDTO, Identifier, MoneyInput, card_to_dto, read_annotations


def register_cards_tools(server: MCPServer[Container]) -> None:
    @server.tool(
        name="get_customer_cards",
        description="Obtiene las tarjetas de un cliente.",
        annotations=read_annotations(),
    )
    async def _get_customer_cards(
        customer_id: Annotated[
            Identifier,
            Field(description="Identificador del cliente; ejemplo CUST-0001."),
        ],
        ctx: Context[Container],
    ) -> list[CardDTO]:
        cards = await get_customer_cards(
            ctx.request_context.lifespan_context.cards_api, customer_id
        )
        return [card_to_dto(card) for card in cards]

    @server.tool(
        name="get_card_status",
        description="Obtiene el estado de una tarjeta.",
        annotations=read_annotations(),
    )
    async def _get_card_status(
        card_id: Annotated[
            Identifier,
            Field(description="Identificador de la tarjeta; ejemplo CARD-0001."),
        ],
        ctx: Context[Container],
    ) -> str:
        status = await get_card_status(
            ctx.request_context.lifespan_context.cards_api, card_id
        )
        return status.value

    @server.tool(
        name="calculate_installment",
        description="Calcula la cuota fija (sistema francés) de un crédito dado capital, tasa por periodo y plazo.",
        annotations=read_annotations(open_world=False),
    )
    def _calculate_installment(
        capital: Annotated[
            MoneyInput,
            Field(description="Capital positivo como string decimal; ejemplo 1000."),
        ],
        tasa: Annotated[
            MoneyInput,
            Field(description="Tasa por periodo no negativa; 0.02 equivale a 2 %."),
        ],
        plazo: Annotated[
            int,
            Field(gt=0, strict=True, description="Número entero positivo de periodos."),
        ],
    ) -> str:
        return str(calculate_installment(Decimal(capital), Decimal(tasa), plazo))
