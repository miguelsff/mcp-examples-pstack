from mcp_server.shared.context import Call

from .schemas import Claim, ClaimRequest


async def handle(request: ClaimRequest, call: Call) -> Claim:
    return await call.bank.claim(request)
