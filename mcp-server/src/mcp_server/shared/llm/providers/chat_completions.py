import asyncio
import os
import re
from dataclasses import dataclass, field
from typing import Literal

import httpx
from pydantic import BaseModel

from mcp_server.settings import _is_loopback

from ..settings import FoundrySettings


def foundry_token(config: FoundrySettings) -> str | None:
    if _is_loopback(config.endpoint.host or ""):
        return None
    token = os.environ.get("SERVER_FOUNDRY_ACCESS_TOKEN", "")
    if config.endpoint.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise ValueError("llm.provider=foundry requires HTTPS and SERVER_FOUNDRY_ACCESS_TOKEN")
    return token


def openai_key() -> str:
    key = os.environ.get("OPENAI_API_KEY", "")
    if not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", key) or "..." in key:
        raise ValueError("llm.provider=openai requires a complete OPENAI_API_KEY")
    return key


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
class ChatCompletionsClient:
    source: Literal["foundry", "openai"]
    url: str
    model: str
    http: httpx.AsyncClient
    timeout: float
    prompt: str
    token: str | None = field(repr=False)

    async def summarize(self, choices: tuple[str, ...], *, request_id: str) -> str:
        request = httpx.Request(
            "POST", self.url,
            headers={"X-Request-Id": request_id},
            json={
                "model": self.model,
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
