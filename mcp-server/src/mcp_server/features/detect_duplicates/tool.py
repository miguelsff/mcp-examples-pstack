from mcp_server.shared.tool import tool

from .handler import handle
from .schemas import Movements, Candidates

detect_duplicates = tool(
    "detect_duplicates", "Busca cargos similares y explica cada coincidencia.",
    "transactions:read", Movements, Candidates, handle,
    readOnlyHint=True, openWorldHint=False,
)
