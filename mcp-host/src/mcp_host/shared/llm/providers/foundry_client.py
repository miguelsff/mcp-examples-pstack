import json
import os
import re
from dataclasses import dataclass, field
from typing import Literal

import httpx
from pydantic import BaseModel

from mcp_host.settings import FoundrySettings, _is_loopback
from mcp_host.shared.llm.client import send
from mcp_host.shared.tracing import model_proposal


def service_token(config: FoundrySettings) -> str | None:
    if _is_loopback(config.endpoint.host or ""):
        return None
    token = os.environ.get("HOST_FOUNDRY_ACCESS_TOKEN", "")
    if config.endpoint.scheme != "https" or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise ValueError("llm.provider=foundry requires HTTPS and HOST_FOUNDRY_ACCESS_TOKEN")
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
    config: FoundrySettings
    http: httpx.AsyncClient
    timeout: float
    token: str | None = field(repr=False)

    async def propose(self, stage: str, choices: tuple[str, ...]) -> object:
        request = httpx.Request(
            "POST", str(self.config.endpoint).rstrip("/") + "/openai/v1/chat/completions",
            json={
                "model": self.config.deployment,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": (
                        'Elige la siguiente lectura válida. Devuelve solo el JSON {"action":"nombre"}.'
                    )},
                    {"role": "user", "content": json.dumps({"stage": stage, "choices": choices})},
                ],
            },
        )
        if self.token:
            request.headers["Authorization"] = f"Bearer {self.token}"
        with model_proposal("Foundry"):
            response = await send(self.http, request, self.timeout)
            choice, = Completion.model_validate_json(response.content).choices
            return json.loads(choice.message.content)
