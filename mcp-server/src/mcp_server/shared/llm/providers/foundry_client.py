import asyncio
import os
import re
from dataclasses import dataclass, field
from typing import ClassVar, Literal

import httpx
from pydantic import BaseModel

from mcp_server.settings import _is_loopback

from ..settings import FoundrySettings


def service_token(config: FoundrySettings) -> str | None:
    if _is_loopback(config.endpoint.host or ""):
        return None
    token = os.environ.get("SERVER_FOUNDRY_ACCESS_TOKEN", "")
    if config.endpoint.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise ValueError("summarize_case: llm.provider=foundry requires HTTPS and SERVER_FOUNDRY_ACCESS_TOKEN")
    return token


class AssistantMessage(BaseModel):
    role: Literal["assistant"]
    content: str
    refusal: None = None
    tool_calls: None = None
    function_call: None = None


class Choice(BaseModel):
    finish_reason: Literal["stop"]
    message: AssistantMessage


class Completion(BaseModel):
    choices: tuple[Choice]


@dataclass(frozen=True)
class FoundryClient:
    source: ClassVar[Literal["foundry"]] = "foundry"
    config: FoundrySettings
    http: httpx.AsyncClient
    timeout: float
    prompt: str
    token: str | None = field(repr=False)

    async def summarize(self, choices: tuple[str, ...], *, request_id: str) -> str:
        request = httpx.Request(
            "POST", str(self.config.endpoint).rstrip("/") + "/openai/v1/chat/completions",
            headers={"X-Request-Id": request_id},
            json={
                "model": self.config.deployment,
                "messages": [
                    {"role": "system", "content": self.prompt},
                    {"role": "user", "content": "\n".join(choices)},
                ],
            },
            extensions={"timeout": httpx.Timeout(self.timeout).as_dict()},
        )
        if self.token:
            request.headers["Authorization"] = f"Bearer {self.token}"
        async with asyncio.timeout(self.timeout):
            response = await self.http.send(request, auth=None, follow_redirects=False)
        response.raise_for_status()
        choice, = Completion.model_validate_json(response.content).choices
        return choice.message.content.strip()
