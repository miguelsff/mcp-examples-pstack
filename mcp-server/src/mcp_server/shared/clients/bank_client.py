from urllib.parse import quote

from mcp_server.features.create_claim.schemas import Claim, ClaimRequest
from mcp_server.features.get_transactions.schemas import Transactions
from mcp_server.features.notify_customer.schemas import NotificationContext
from mcp_server.features.reverse_transaction.schemas import Reversal
from mcp_server.shared.models.transaction import TransactionPair
from mcp_server.shared.security.identity import Failure

from .api import API


class BankClient(API):
    async def transactions(self, dates: dict, pair: TransactionPair | None = None):
        return await self.request(
            "GET", "/transactions", "bank:read", Transactions, params=dates,
            resource={"pair": pair.model_dump()} if pair else {},
        )

    async def claim(self, request: ClaimRequest):
        return await self.request(
            "POST", "/claims", "bank:claims:create", Claim,
            resource={"pair": request.pair.model_dump()}, body=request.model_dump(),
        )

    async def reversal(self, claim_id: str, *, lookup: bool):
        return await self.request(
            "GET" if lookup else "POST", claim_path(claim_id) + "/reversal",
            "bank:claims:read" if lookup else "bank:reverse", Reversal,
            resource={"claim_id": claim_id},
        )

    async def notification_context(self, claim_id: str):
        return await self.request(
            "GET", claim_path(claim_id) + "/notification-context", "bank:claims:read",
            NotificationContext, resource={"claim_id": claim_id},
        )


def claim_path(claim_id: str):
    if claim_id in (".", ".."):
        raise Failure("invalid_input")
    return "/claims/" + quote(claim_id, safe="")
