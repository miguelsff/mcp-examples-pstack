from urllib.parse import urljoin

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
        url = urljoin(self.bank.url, "/messages")
        return NotificationClient(self.cas, self.tool, url)
