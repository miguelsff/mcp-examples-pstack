from mcp_server.features.ports import PaymentCheck

from .schemas import Payment, Verification


async def handle(request: Payment, call: PaymentCheck) -> Verification:
    return await call.verify(request.pair)
