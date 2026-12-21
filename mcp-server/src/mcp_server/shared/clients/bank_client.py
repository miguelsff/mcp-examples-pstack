from mcp_server.shared.models.transaction import Claim, ClaimRequest, TransactionPair, Transactions

from .api import API


class BankClient(API):
    async def transactions(self, dates: dict, pair: TransactionPair | None = None):
        return await self.request(
            "GET", "/transactions", "bank:read", Transactions, params=dates,
            resource={"pair": pair.model_dump()} if pair else {},
        )

    async def claim(self, request: ClaimRequest) -> Claim:
        return await self.request(
            "POST", "/claims", "bank:claims:create", Claim,
            resource={"pair": request.pair.model_dump()}, body=request.model_dump(),
        )
