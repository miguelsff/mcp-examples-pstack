from mcp_server.shared.tool import tool

from .handler import handle
from .schemas import Case, Summary

summarize_case = tool(
    "summarize_case", "Resume los hechos comprobados e indica el origen del texto.",
    "cases:summarize", Case, Summary, handle,
    readOnlyHint=True, openWorldHint=False,
)
