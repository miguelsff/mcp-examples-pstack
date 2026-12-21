from pydantic import field_validator

from mcp_server.shared.security.identity import Credentials, Session


class CustomerSession(Session):
    @field_validator("role")
    @classmethod
    def require_customer(cls, role: str) -> str:
        if role not in ("customer_claims", "customer_read"):
            raise ValueError("Se requiere una sesión de cliente")
        return role


def load_credentials() -> Credentials:
    return Credentials.load(
        env_prefix="FRAUD", service_key="FRAUD_SERVER_MOCKS_TOKEN", audience_key="FRAUD_MCP_AUDIENCE",
        session_type=CustomerSession,
    )
