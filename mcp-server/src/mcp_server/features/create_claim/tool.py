from functools import partial

from mcp_server.shared.tool import Classification, tool

from .handler import handle
from .schemas import Claim, ClaimRequest


def charges(request: ClaimRequest) -> dict:
    return {"pair": request.pair.model_dump()}


create_claim = tool(
    "create_claim",
    "Registra un reclamo en el banco con consentimiento del cliente. Repetir el mismo par conserva el número de reclamo.",
    "claims:create", ClaimRequest, Claim, partial(handle, response=Claim),
    consent_resource=charges, ownership_resource=charges,
    classification=Classification("write", "restricted", "high"),
    requires=("bank",),
    title="Registrar reclamo",
    readOnlyHint=False, openWorldHint=False,
    destructiveHint=False, idempotentHint=True,
)
