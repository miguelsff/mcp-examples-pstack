"""Tools de cuentas: validan, invocan casos de uso y convierten resultados."""

from __future__ import annotations

from typing import Annotated

from mcp.server.mcpserver import Context, MCPServer
from mcp_server.application.accounts import (
    get_account_balance,
    get_account_transactions,
    get_customer_accounts,
)
from mcp_server.infrastructure.bootstrap import Container
from pydantic import Field

from ._dto import (
    AccountDTO,
    BalanceDTO,
    Identifier,
    LocalDateInput,
    MovementDTO,
    account_to_dto,
    balance_to_dto,
    movement_to_dto,
    read_annotations,
)


def register_accounts_tools(server: MCPServer[Container]) -> None:
    @server.tool(
        name="get_customer_accounts",
        description="Obtiene las cuentas de un cliente.",
        annotations=read_annotations(),
    )
    async def _get_customer_accounts(
        customer_id: Annotated[
            Identifier,
            Field(description="Identificador del cliente; ejemplo CUST-0001."),
        ],
        ctx: Context[Container],
    ) -> list[AccountDTO]:
        accounts = await get_customer_accounts(
            ctx.request_context.lifespan_context.accounts_api, customer_id
        )
        return [account_to_dto(account) for account in accounts]

    @server.tool(
        name="get_account_balance",
        description="Obtiene el saldo de una cuenta.",
        annotations=read_annotations(),
    )
    async def _get_account_balance(
        account_id: Annotated[
            Identifier,
            Field(description="Identificador de la cuenta; ejemplo ACC-0001."),
        ],
        ctx: Context[Container],
    ) -> BalanceDTO:
        balance = await get_account_balance(
            ctx.request_context.lifespan_context.accounts_api, account_id
        )
        return balance_to_dto(balance)

    @server.tool(
        name="get_account_transactions",
        description="Obtiene los movimientos de una cuenta en un rango de fechas opcional.",
        annotations=read_annotations(),
    )
    async def _get_account_transactions(
        account_id: Annotated[
            Identifier,
            Field(description="Identificador de la cuenta; ejemplo ACC-0001."),
        ],
        ctx: Context[Container],
        date_from: Annotated[
            LocalDateInput | None,
            Field(description="Inicio ISO sin zona: YYYY-MM-DD o fecha/hora con T."),
        ] = None,
        date_to: Annotated[
            LocalDateInput | None,
            Field(
                description="Fin ISO sin zona; debe ser igual o posterior al inicio."
            ),
        ] = None,
    ) -> list[MovementDTO]:
        movements = await get_account_transactions(
            ctx.request_context.lifespan_context.accounts_api,
            account_id,
            date_from=date_from,
            date_to=date_to,
        )
        return [movement_to_dto(movement) for movement in movements]
