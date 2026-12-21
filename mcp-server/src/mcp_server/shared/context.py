from dataclasses import dataclass

from mcp_server.settings import Settings

from .clients.bank_client import BankClient
from .clients.notification_client import NotificationClient
from .clients.payment_client import PaymentClient
from .llm.client import LLMClient
from .security.cas import CAS


@dataclass(frozen=True)
class Call:
    tool: str
    cas: CAS
    settings: Settings
    llm: LLMClient

    @property
    def bank(self):
        return BankClient(self.cas, self.tool, str(self.settings.clients.bank_url).rstrip("/"))

    @property
    def payments(self):
        return PaymentClient(self.cas, self.tool, str(self.settings.clients.payment_url).rstrip("/"))

    @property
    def messages(self):
        url = str(self.settings.clients.notification_url).rstrip("/")
        return NotificationClient(self.cas, self.tool, url)
