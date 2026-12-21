from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class MockClient:
    http: httpx.AsyncClient
    url: str

    async def scenarios(self) -> object:
        request = httpx.Request("GET", self.url.rstrip("/") + "/scenarios")
        response = await self.http.send(request, auth=None, follow_redirects=False)
        response.raise_for_status()
        return response.json()
