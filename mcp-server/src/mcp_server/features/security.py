from typing import Literal

from mcp_server.shared.models.transaction import Credit, Currency, Text
from mcp_server.shared.security.identity import Claims, Credentials, Session


class DemoSession(Session):
    def permits(self, scope: str) -> bool:
        return scope != "transactions:reverse" and super().permits(scope)


class Confirmation(Claims):
    purpose: Literal["confirmation"]
    scope: Literal["transactions:reverse"]
    attention_id: Text
    approval_ref: Text
    claim_id: Text
    transaction_id: Text
    amount: Credit
    currency: Currency

    def permits(self, scope: str) -> bool:
        return scope == self.scope


def load_credentials() -> Credentials:
    return Credentials.load(
        env_prefix="FRAUD", service_key="FRAUD_SERVER_MOCKS_TOKEN", audience_key="FRAUD_MCP_AUDIENCE",
        session_type=DemoSession, confirmation_type=Confirmation,
    )
