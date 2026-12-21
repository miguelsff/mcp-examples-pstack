from mcp_server.features.verify_payment.schemas import Verification
from mcp_server.shared.models.transaction import TransactionPair
from mcp_server.shared.security.identity import Failure

from .api import API


class PaymentClient(API):
    async def verify(self, pair: TransactionPair):
        payload = {"pair": pair.model_dump()}
        try:
            return await self.request(
                "POST", "/verify", "payments:verify", Verification,
                resource=payload, body=payload,
            )
        except Failure as error:
            if error.code != "upstream_unavailable":
                raise
            return Verification(verdict="inconclusive")
