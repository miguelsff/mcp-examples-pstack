import asyncio
from typing import Protocol

import httpx

from mcp_host.shared.tracing import service_call


class LLMClient(Protocol):
    async def propose(self, stage: str, choices: tuple[str, ...]) -> object: ...


async def send(
    http: httpx.AsyncClient, request: httpx.Request, timeout: float, *, operation: tuple[str, str] | None = None,
) -> httpx.Response:
    request.extensions["timeout"] = httpx.Timeout(timeout).as_dict()
    async with asyncio.timeout(timeout):
        response = await service_call(http, request, operation)
    return response.raise_for_status()
