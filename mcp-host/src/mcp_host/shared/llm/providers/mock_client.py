from dataclasses import dataclass

import httpx

from mcp_host.shared.llm.client import send


@dataclass(frozen=True)
class MockClient:
    http: httpx.AsyncClient
    url: str
    timeout: float = 5.0

    async def scenarios(self) -> object:
        request = httpx.Request("GET", self.url.rstrip("/") + "/scenarios")
        response = await send(self.http, request, self.timeout, operation=("Foundry", "scenarios"))
        return response.json()
