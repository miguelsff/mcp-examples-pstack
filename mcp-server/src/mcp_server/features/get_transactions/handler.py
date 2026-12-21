from mcp_server.features.context import DemoCall

from .schemas import Dates, Transactions


async def handle(request: Dates, call: DemoCall) -> Transactions:
    return await call.bank.transactions(request.model_dump(mode="json"))
