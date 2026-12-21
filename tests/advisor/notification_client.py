from mcp_server.shared.clients.api import API

from .notify_customer.schemas import Notification, NotificationContext


class NotificationClient(API):
    async def send(self, claim_id: str, request_id: str, context: NotificationContext):
        return await self.request(
            "POST", "/notifications", "messages:send", Notification,
            resource={"claim_id": claim_id},
            body={"claim_id": claim_id, "request_id": request_id, **context.model_dump()},
        )

    async def lookup(self, claim_id: str, request_id: str):
        return await self.request(
            "GET", "/notifications", "messages:read", Notification,
            resource={"claim_id": claim_id},
            params={"claim_id": claim_id, "request_id": request_id},
        )
