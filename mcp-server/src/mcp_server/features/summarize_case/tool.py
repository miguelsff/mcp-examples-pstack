from pathlib import Path

import httpx

from mcp_server.shared.llm.client import LLMClient
from mcp_server.shared.llm.settings import LlmSettings
from mcp_server.shared.tool import Classification, tool

from .handler import handle
from .schemas import Case, Summary

PROMPT = Path(__file__).with_name("prompt.md")

summarize_case = tool(
    "summarize_case",
    "Resume los hechos con un modelo e indica el origen del texto. Puede consultar al procesador de pagos externo.",
    "cases:summarize", Case, Summary, handle,
    ownership_resource=lambda req: {"pair": req.pair.model_dump()},
    classification=Classification("read", "restricted", "medium"),
    requires=("bank", "payment", "llm"),
    title="Resumir el caso",
    readOnlyHint=True, openWorldHint=True,
)


def load_model(settings: LlmSettings, http: httpx.AsyncClient) -> LLMClient:
    try:
        prompt = PROMPT.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ValueError("summarize_case: prompt.md is missing") from None
    except UnicodeError:
        raise ValueError("summarize_case: prompt.md must be UTF-8") from None
    except OSError:
        raise ValueError("summarize_case: prompt.md is not readable") from None
    if not prompt.strip():
        raise ValueError("summarize_case: prompt.md is empty")
    try:
        from mcp_server.shared.llm.factory import select_provider

        return select_provider(settings, http, prompt)
    except ImportError:
        raise ValueError("summarize_case: llm.provider is not installed") from None
    except ValueError as exc:
        raise ValueError(f"summarize_case: {exc}") from None
