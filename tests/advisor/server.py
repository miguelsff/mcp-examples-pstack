"""Punto de entrada exclusivo de las regresiones que usan una sesión de asesor."""
from dataclasses import replace
from typing import Literal
from unittest.mock import patch

from pydantic import Field

from mcp_server import registry, server
from mcp_server.features.create_claim.schemas import ClaimRequest
from mcp_server.features.context import DemoCall
from mcp_server.shared.models.transaction import Model, Text

from .context import AdvisorCall
from .notify_customer.tool import notify_customer
from .reverse_transaction.tool import reverse_transaction
from .security import load_credentials


class AdvisorClaim(Model):
    claim_id: Text = Field(pattern=r"^REC-[0-9]+$")
    status: Literal["pending_review", "resolved_no_duplicate", "awaiting_confirmation", "reversed"]


async def register(request: ClaimRequest, call: AdvisorCall):
    return await call.bank.request(
        "POST", "/claims", "bank:claims:create", AdvisorClaim,
        resource={"pair": request.pair.model_dump()}, body=request.model_dump(),
    )


def build_catalog(settings, http):
    demo = registry.build_catalog(settings, http)

    def context(name, cas):
        call = demo.context(name, cas)
        assert isinstance(call, DemoCall)
        return AdvisorCall(name, cas, call.settings, call.llm)

    tools = [
        replace(tool, handler=register, output_model=AdvisorClaim) if tool.name == "create_claim" else tool
        for tool in demo.tools
    ]
    return replace(demo, tools=[*tools, reverse_transaction, notify_customer], context=context)


def advisor_registry():
    return patch.multiple(server, build_catalog=build_catalog, load_credentials=load_credentials)


if __name__ == "__main__":
    with advisor_registry():
        server.main()
