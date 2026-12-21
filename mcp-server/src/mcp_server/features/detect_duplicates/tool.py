from functools import partial

from mcp_server.shared.tool import ToolDefinition, tool

from .handler import handle
from .schemas import Candidates, Movements


def detect_duplicates(window: int) -> ToolDefinition:
    return tool(
        "detect_duplicates", "Busca cargos similares y explica cada coincidencia.",
        "transactions:read", Movements, Candidates, partial(handle, window=window),
        readOnlyHint=True, openWorldHint=False,
    )
