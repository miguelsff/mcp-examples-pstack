from mcp_server.shared.tool import tool

from .handler import handle
from .schemas import Claim, ClaimRequest


def charges(request: ClaimRequest) -> dict:
    return {"pair": request.pair.model_dump()}


create_claim = tool(
    "create_claim", "Registra o actualiza el reclamo con consentimiento vigente.",
    "claims:create", ClaimRequest, Claim, handle,
    consent_resource=charges, ownership_resource=charges,
    readOnlyHint=False, openWorldHint=False,
    destructiveHint=False, idempotentHint=True,
)
