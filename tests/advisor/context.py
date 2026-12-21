import os

from mcp_server.features.context import DemoCall

from .bank import AdvisorBank
from .notification_client import NotificationClient


class AdvisorCall(DemoCall):
    @property
    def bank(self):
        bank = super().bank
        return AdvisorBank(bank.cas, bank.tool, bank.url, bank.timeout)

    @property
    def messages(self):
        url = os.getenv("TEST_MESSAGES_URL", "http://127.0.0.1:8300/messages")
        return NotificationClient(self.cas, self.tool, url)
