from mcp_server.features.context import DemoCall
from mcp_server.shared.errors import Failure
from mcp_server.shared.models.transaction import Model

from .schemas import ClaimRequest


async def handle[T: Model](request: ClaimRequest, call: DemoCall, *, response: type[T]) -> T:
    try:
        return await call.bank.claim(request, response)
    except Failure as error:
        if error.code != "upstream_unavailable":
            raise
        raise Failure("outcome_unknown", transient=error.transient) from None
