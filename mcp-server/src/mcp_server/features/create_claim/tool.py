from mcp_server.shared.tool import tool

from .handler import handle
from .schemas import ClaimRequest, Claim

create_claim = tool(
    "create_claim", "Registra o actualiza el reclamo con consentimiento vigente.",
    "claims:create", ClaimRequest, Claim, handle,
    readOnlyHint=False, openWorldHint=False,
    destructiveHint=False, idempotentHint=True,
)
