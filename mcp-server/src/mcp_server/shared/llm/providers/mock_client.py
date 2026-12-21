import asyncio
from dataclasses import dataclass
from typing import ClassVar, Literal

import httpx
from pydantic import BaseModel, ConfigDict


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    summary: str


@dataclass(frozen=True)
class MockClient:
    source: ClassVar[Literal["mock"]] = "mock"
    http: httpx.AsyncClient
    url: str
    timeout: float
    prompt: str

    async def summarize(self, choices: tuple[str, ...], *, request_id: str) -> str:
        request = httpx.Request(
            "POST", self.url.rstrip("/") + "/summary", json={"prompt": self.prompt, "choices": choices},
            headers={"X-Request-Id": request_id},
            extensions={"timeout": httpx.Timeout(self.timeout).as_dict()},
        )
        async with asyncio.timeout(self.timeout):
            response = await self.http.send(request, auth=None, follow_redirects=False)
        response.raise_for_status()
        return Reply.model_validate_json(response.content).summary
