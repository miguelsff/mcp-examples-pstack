from mcp_server.shared.tool import Classification, tool

from .handler import handle
from .schemas import NotificationRequest, Notification

notify_customer = tool(
    "notify_customer", "Envía el resultado del reclamo al destinatario registrado por el banco.",
    "notifications:send", NotificationRequest, Notification, handle,
    classification=Classification("write", "confidential", "high"),
    title="notify_customer",
    readOnlyHint=False, openWorldHint=True,
    destructiveHint=False, idempotentHint=False,
)
