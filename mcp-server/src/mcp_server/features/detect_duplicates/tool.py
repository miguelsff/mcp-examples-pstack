from functools import partial

from mcp_server.shared.tool import Classification, ToolDefinition, tool

from .handler import handle
from .schemas import Candidates, Movements


def detect_duplicates(window: int) -> ToolDefinition:
    return tool(
        "detect_duplicates",
        "Compara los movimientos recibidos y explica las posibles coincidencias, sin verificar el pago.",
        "transactions:read", Movements, Candidates, partial(handle, window=window),
        classification=Classification("read", "confidential", "medium"),
        title="Comparar cargos",
        readOnlyHint=True, openWorldHint=False,
    )
