"""Adapter asíncrono: valida el contrato público antes de entregar datos al caso de uso."""

from __future__ import annotations

import json
from types import TracebackType
from typing import Any, Generic, Self, TypeVar

from agent_framework import MCPStreamableHTTPTool
from agent_framework.exceptions import ToolExecutionException
from pydantic import BaseModel, TypeAdapter, ValidationError

from mcp_client.domain.dto import AccountDTO, BalanceDTO, CardDTO, MovementDTO
from mcp_client.domain.errors import (
    ToolCallError,
    ToolContractError,
    ToolTransportError,
)
from mcp_client.domain.ports import BankingToolsPort

T = TypeVar("T")


class _Envelope(BaseModel, Generic[T]):
    result: T


class AgentFrameworkToolsClient(BankingToolsPort):
    def __init__(self, tool: MCPStreamableHTTPTool) -> None:
        self._tool = tool

    async def __aenter__(self) -> Self:
        try:
            await self._tool.__aenter__()
        except Exception as exc:
            raise ToolTransportError(
                "connect", "No se pudo conectar con el servidor MCP."
            ) from exc
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self._tool.__aexit__(exc_type, exc_val, exc_tb)

    async def _call(self, name: str, schema: TypeAdapter[T], **kwargs: Any) -> T:
        try:
            result = await self._tool.call_tool(name, **kwargs)
        except ToolExecutionException as exc:
            raise ToolCallError(name, "La herramienta rechazó la operación.") from exc
        except Exception as exc:
            raise ToolTransportError(
                name, "No se pudo completar la llamada MCP."
            ) from exc
        try:
            # Agent Framework entrega el JSON de structured_content como un bloque.
            if isinstance(result, list):
                if len(result) != 1:
                    raise ValueError("se esperaba un único bloque")
                text = getattr(result[0], "text", None)
            else:
                text = result
            if not isinstance(text, str):
                raise TypeError("se esperaba texto JSON")
            data = json.loads(text)
            return schema.validate_python(data, strict=True)
        except (ValueError, TypeError, ValidationError) as exc:
            raise ToolContractError(
                name, "La respuesta MCP incumple el contrato."
            ) from exc

    async def list_tool_names(self) -> set[str]:
        return {function.name for function in self._tool.functions}

    async def get_customer_accounts(self, customer_id: str) -> list[AccountDTO]:
        data = await self._call(
            "get_customer_accounts",
            TypeAdapter(_Envelope[list[AccountDTO]]),
            customer_id=customer_id,
        )
        return data.result

    async def get_account_balance(self, account_id: str) -> BalanceDTO:
        return await self._call(
            "get_account_balance", TypeAdapter(BalanceDTO), account_id=account_id
        )

    async def get_account_transactions(
        self,
        account_id: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> list[MovementDTO]:
        kwargs: dict[str, Any] = {"account_id": account_id}
        if date_from is not None:
            kwargs["date_from"] = date_from
        if date_to is not None:
            kwargs["date_to"] = date_to
        data = await self._call(
            "get_account_transactions",
            TypeAdapter(_Envelope[list[MovementDTO]]),
            **kwargs,
        )
        return data.result

    async def get_customer_cards(self, customer_id: str) -> list[CardDTO]:
        data = await self._call(
            "get_customer_cards",
            TypeAdapter(_Envelope[list[CardDTO]]),
            customer_id=customer_id,
        )
        return data.result

    async def get_card_status(self, card_id: str) -> str:
        data = await self._call(
            "get_card_status", TypeAdapter(_Envelope[str]), card_id=card_id
        )
        return data.result

    async def calculate_installment(self, capital: str, tasa: str, plazo: int) -> str:
        data = await self._call(
            "calculate_installment",
            TypeAdapter(_Envelope[str]),
            capital=capital,
            tasa=tasa,
            plazo=plazo,
        )
        return data.result

    async def summarize_transactions(self, movements: list[MovementDTO]) -> str:
        data = await self._call(
            "summarize_transactions",
            TypeAdapter(_Envelope[str]),
            movements=[movement.model_dump() for movement in movements],
        )
        return data.result
