from mcp_server.shared.tool import Classification, tool

from .handler import handle
from .schemas import Case, Summary

summarize_case = tool(
    "summarize_case",
    "Resume los hechos con un modelo e indica el origen del texto. Puede consultar al procesador de pagos externo.",
    "cases:summarize", Case, Summary, handle,
    ownership_resource=lambda req: {"pair": req.pair.model_dump()},
    classification=Classification("read", "confidential", "medium"),
    title="Resumir el caso",
    readOnlyHint=True, openWorldHint=True,
)
