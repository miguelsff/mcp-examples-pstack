from mcp_server.shared.tool import Classification, tool

from .handler import handle
from .schemas import ReversalRequest, Reversal

reverse_transaction = tool(
    "reverse_transaction", "Extorna el cargo confirmado por el asesor para este reclamo.",
    "transactions:reverse", ReversalRequest, Reversal, handle,
    classification=Classification("write", "confidential", "high"),
    title="reverse_transaction",
    readOnlyHint=False, openWorldHint=False,
    destructiveHint=True, idempotentHint=True,
)
