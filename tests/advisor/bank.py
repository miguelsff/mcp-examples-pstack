from urllib.parse import quote

from mcp_server.shared.clients.bank_client import BankClient
from mcp_server.shared.security.identity import Failure

from .notify_customer.schemas import NotificationContext
from .reverse_transaction.schemas import Reversal


class AdvisorBank(BankClient):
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
