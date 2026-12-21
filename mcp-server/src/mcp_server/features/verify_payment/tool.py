from mcp_server.shared.tool import Classification, tool

from .handler import handle
from .schemas import Payment, Verification

verify_payment = tool(
    "verify_payment",
    "Contrasta dos cargos con la evidencia del procesador de pagos externo.",
    "payments:verify", Payment, Verification, handle,
    ownership_resource=lambda request: {"pair": request.pair.model_dump()},
    classification=Classification("read", "restricted", "medium"),
    requires=("payment",),
    title="Verificar el pago",
    readOnlyHint=True, openWorldHint=True,
)
