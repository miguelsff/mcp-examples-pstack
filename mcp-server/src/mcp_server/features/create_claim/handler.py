from mcp_server.features.context import DemoCall

from .schemas import Claim, ClaimRequest


async def handle(request: ClaimRequest, call: DemoCall) -> Claim:
    return await call.bank.claim(request)
