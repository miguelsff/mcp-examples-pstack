from mcp_server.shared.tool import Classification, tool

from .handler import handle
from .schemas import Dates, Transactions

get_transactions = tool(
    "get_transactions",
    "Consulta en el banco los movimientos autorizados del cliente, con fechas opcionales.",
    "transactions:read", Dates, Transactions, handle,
    classification=Classification("read", "restricted", "medium"),
    requires=("bank",),
    title="Consultar movimientos",
    ownership_resource=lambda _: {}, readOnlyHint=True, openWorldHint=False,
)
