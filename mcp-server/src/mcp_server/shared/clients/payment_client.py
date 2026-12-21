from mcp_server.shared.models.transaction import TransactionPair, Verification

from .api import API


class PaymentClient(API):
    async def verify(self, pair: TransactionPair):
        payload = {"pair": pair.model_dump()}
        return await self.request(
            "POST", "/verify", "payments:verify", Verification,
            resource=payload, body=payload,
        )
