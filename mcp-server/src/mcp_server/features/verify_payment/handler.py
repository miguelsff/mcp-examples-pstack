from mcp_server.features.context import DemoCall

from .schemas import Payment, Verification


async def handle(request: Payment, call: DemoCall) -> Verification:
    return await call.payments.verify(request.pair)
