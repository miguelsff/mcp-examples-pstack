from typing import Literal, Protocol

import httpx

from mcp_server.shared.errors import Failure, dependency_failure
from mcp_server.shared.tracing import Trace

Source = Literal["mock", "ollama", "foundry", "openai"]


class LLMClient(Protocol):
    @property
    def source(self) -> Source: ...

    async def summarize(self, choices: tuple[str, ...], *, request_id: str) -> str: ...


async def choose(model: LLMClient, choices: tuple[str, ...], trace: Trace) -> str:
    component = {"mock": "Foundry", "foundry": "Foundry", "ollama": "Ollama", "openai": "OpenAI"}[model.source]
    with trace.step(component, "summary"):
        try:
            text = await model.summarize(choices, request_id=trace.request_id)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, TimeoutError) as exc:
            raise dependency_failure(exc) from None
        if text not in choices:
            raise Failure("upstream_unavailable")
        return text
