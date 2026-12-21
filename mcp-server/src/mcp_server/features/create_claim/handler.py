from mcp_server.features.ports import ClaimRegistration
from mcp_server.shared.errors import Failure

from .schemas import Claim, ClaimRequest


async def handle(request: ClaimRequest, call: ClaimRegistration) -> Claim:
    try:
        return await call.claim(request)
    except Failure as error:
        if error.code != "upstream_unavailable":
            raise
        raise Failure("outcome_unknown", transient=error.transient) from None
