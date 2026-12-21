from mcp_server.shared.tool import tool

from .handler import handle
from .schemas import Dates, Transactions

get_transactions = tool(
    "get_transactions", "Consulta los movimientos de la atención asignada.",
    "transactions:read", Dates, Transactions, handle,
    ownership_resource=lambda _: {}, readOnlyHint=True, openWorldHint=False,
)
