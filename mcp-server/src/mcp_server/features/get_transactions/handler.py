from mcp_server.shared.context import Call

from .schemas import Dates, Transactions


async def handle(request: Dates, call: Call) -> Transactions:
    return await call.bank.transactions(request.model_dump(mode="json"))
