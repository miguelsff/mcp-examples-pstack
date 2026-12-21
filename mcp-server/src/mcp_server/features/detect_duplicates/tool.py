from mcp_server.shared.tool import Classification, tool

from .handler import handle
from .schemas import Candidates, Movements

detect_duplicates = tool(
    "detect_duplicates",
    "Compara los movimientos recibidos y explica las posibles coincidencias, sin verificar el pago.",
    "transactions:read", Movements, Candidates, handle,
    requires=("window",),
    classification=Classification("read", "restricted", "medium"),
    title="Comparar cargos",
    readOnlyHint=True, openWorldHint=False,
)
