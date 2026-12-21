from mcp_server.shared.context import Call

from .schemas import Payment, Verification


async def handle(request: Payment, call: Call) -> Verification:
    return await call.payments.verify(request.pair)
