from typing import Protocol

from mcp_server.shared.errors import Failure

from .schemas import Dates, Transactions


class Reader(Protocol):
    async def transactions(self, dates: dict) -> Transactions: ...


class Query(Protocol):
    @property
    def products(self) -> frozenset[str]: ...

    @property
    def bank(self) -> Reader: ...


async def handle(request: Dates, call: Query) -> Transactions:
    result = await call.bank.transactions(request.model_dump(mode="json"))
    if any(tx.card_id not in call.products for tx in result.transactions):
        raise Failure("forbidden")
    return result
