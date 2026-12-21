from uuid import uuid4

from mcp_server.features.context import DemoCall
from mcp_server.shared.security.identity import Failure

from .schemas import Notification, NotificationRequest


async def handle(request: NotificationRequest, call: DemoCall) -> Notification:
    claim = request.claim_id
    context = await call.bank.notification_context(claim)
    messages = call.messages
    request_id = uuid4().hex
    try:
        return await messages.send(claim, request_id, context)
    except Failure as error:
        if error.code != "upstream_unavailable":
            raise
        try:
            return await messages.lookup(claim, request_id)
        except Failure:
            raise Failure("outcome_unknown") from None
