from typing import Literal

from mcp_server.shared.models.transaction import Model, Text


class NotificationRequest(Model):
    claim_id: Text


class Notification(Model):
    notification_id: Text
    status: Literal["sent"]


class NotificationContext(Model):
    recipient_ref: Text
    template: Literal["pending_review", "resolved_no_duplicate", "awaiting_confirmation", "reversed"]
    template_data: dict[str, str]
