from dataclasses import dataclass

from mcp_server.shared.clients.bank_client import BankClient
from mcp_server.shared.clients.notification_client import NotificationClient
from mcp_server.shared.clients.payment_client import PaymentClient
from mcp_server.shared.context import Call
from mcp_server.shared.llm.client import LLMClient

from .settings import DemoSettings


@dataclass(frozen=True)
class DemoCall(Call):
    settings: DemoSettings
    llm: LLMClient

    @property
    def bank(self):
        clients = self.settings.clients
        return BankClient(self.cas, self.tool, str(clients.bank_url).rstrip("/"), clients.bank_timeout_seconds)

    @property
    def payments(self):
        clients = self.settings.clients
        return PaymentClient(
            self.cas, self.tool, str(clients.payment_url).rstrip("/"), timeout=clients.payment_timeout_seconds,
        )

    @property
    def messages(self):
        url = str(self.settings.clients.notification_url).rstrip("/")
        return NotificationClient(self.cas, self.tool, url)
