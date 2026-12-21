from mcp_server.shared.tool import tool

from .handler import handle
from .schemas import Claim, ClaimRequest

create_claim = tool(
    "create_claim", "Registra o actualiza el reclamo con consentimiento vigente.",
    "claims:create", ClaimRequest, Claim, handle,
    consent_resource=lambda request: {"pair": request.pair.model_dump()},
    readOnlyHint=False, openWorldHint=False,
    destructiveHint=False, idempotentHint=True,
)
