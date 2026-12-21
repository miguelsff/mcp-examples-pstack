from mcp_server.shared.tool import tool

from .handler import handle
from .schemas import Payment, Verification

verify_payment = tool(
    "verify_payment", "Contrasta dos cargos con la evidencia del procesador.",
    "payments:verify", Payment, Verification, handle,
    ownership_resource=lambda request: {"pair": request.pair.model_dump()},
    readOnlyHint=True, openWorldHint=True,
)
