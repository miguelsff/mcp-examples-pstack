import httpx

from .features.context import DemoCall, configure
from .features.create_claim.tool import create_claim
from .features.detect_duplicates.tool import detect_duplicates
from .features.get_transactions.tool import get_transactions
from .features.schema import schema
from .features.summarize_case.tool import summarize_case
from .features.verify_payment.tool import verify_payment
from .settings import Settings
from .shared.context import Call
from .shared.security.identity import Credentials
from .shared.tool import Catalog

__all__ = ["build_catalog", "load_credentials"]

TOOLS = (
    get_transactions,
    detect_duplicates,
    verify_payment,
    summarize_case,
    create_claim,
)
# Un recurso compartido se diagnostica con la primera herramienta que lo necesita.
REQUIRED_BY: dict[str, str] = {}
for tool in TOOLS:
    for resource in tool.requires:
        REQUIRED_BY.setdefault(resource, tool.name)


def load_credentials() -> Credentials:
    return Credentials.load(
        roles=("customer_claims", "customer_read"),
        env_prefix="FRAUD", service_key="FRAUD_SERVER_MOCKS_TOKEN", audience_key="FRAUD_MCP_AUDIENCE",
    )


def build_catalog(settings: Settings, http: httpx.AsyncClient) -> Catalog:
    provider = None
    if settings.llm is not None:
        from .features.summarize_case.tool import load_model

        provider = load_model(settings.llm, http)
    resources = {tool.name: configure(tool, settings, provider) for tool in TOOLS}

    def context(name, cas):
        if name not in resources:
            return Call(name, cas)
        return DemoCall(name, cas, resources[name])

    return Catalog(TOOLS, name="Fraude", context=context, schema=schema)
