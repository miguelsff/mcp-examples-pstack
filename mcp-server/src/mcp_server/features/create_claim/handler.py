from mcp_server.features.context import DemoCall
from mcp_server.shared.errors import Failure

from .schemas import Claim, ClaimRequest


async def handle(request: ClaimRequest, call: DemoCall) -> Claim:
    try:
        claim = await call.bank.claim(request)
    except Failure as error:
        if error.code != "upstream_unavailable":
            raise
        raise Failure("outcome_unknown", transient=error.transient) from None
    if call.cas.identity.claims.role != "advisor" and claim.status != "awaiting_confirmation":
        raise Failure("outcome_unknown")
    return claim
