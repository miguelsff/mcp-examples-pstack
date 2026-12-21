from mcp_server.shared.tool import tool

from .handler import handle
from .schemas import ReversalRequest, Reversal

reverse_transaction = tool(
    "reverse_transaction", "Extorna el cargo confirmado por el asesor para este reclamo.",
    "transactions:reverse", ReversalRequest, Reversal, handle,
    readOnlyHint=False, openWorldHint=False,
    destructiveHint=True, idempotentHint=True,
)
