from mcp_server.features.create_claim.schemas import ClaimRequest
from mcp_server.features.get_transactions.schemas import Transactions
from mcp_server.shared.models.transaction import Model, TransactionPair

from .api import API


class BankClient(API):
    async def transactions(self, dates: dict, pair: TransactionPair | None = None):
        return await self.request(
            "GET", "/transactions", "bank:read", Transactions, params=dates,
            resource={"pair": pair.model_dump()} if pair else {},
        )

    async def claim[T: Model](self, request: ClaimRequest, response: type[T]) -> T:
        return await self.request(
            "POST", "/claims", "bank:claims:create", response,
            resource={"pair": request.pair.model_dump()}, body=request.model_dump(),
        )
