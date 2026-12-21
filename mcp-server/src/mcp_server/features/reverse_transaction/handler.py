from mcp_server.features.context import DemoCall
from mcp_server.features.security import Confirmation
from mcp_server.shared.security.identity import Failure

from .schemas import Reversal, ReversalRequest


async def handle(request: ReversalRequest, call: DemoCall) -> Reversal:
    approval = call.cas.identity.claims
    if not isinstance(approval, Confirmation) or approval.claim_id != request.claim_id:
        raise Failure("forbidden")
    bank = call.bank
    try:
        receipt = await bank.reversal(request.claim_id, lookup=False)
    except Failure as error:
        if error.code not in ("upstream_unavailable", "claim_not_reversible"):
            raise
        try:
            receipt = await bank.reversal(request.claim_id, lookup=True)
        except Failure as lookup_error:
            if error.code == "claim_not_reversible" and lookup_error.code == "not_found":
                raise error from None
            raise Failure("outcome_unknown") from None
    if (receipt.amount, receipt.currency) != (approval.amount, approval.currency):
        raise Failure("outcome_unknown")
    return receipt
