import json
from dataclasses import dataclass

import httpx

from mcp_host.settings import OllamaSettings
from mcp_host.shared.llm.client import send


@dataclass(frozen=True)
class OllamaClient:
    config: OllamaSettings
    http: httpx.AsyncClient
    temperature: float
    timeout: float = 5.0

    async def propose(self, stage: str, choices: tuple[str, ...]) -> object:
        request = httpx.Request(
            "POST", str(self.config.base_url).rstrip("/") + "/api/chat",
            json={
                "model": self.config.model,
                "stream": False,
                "format": "json",
                "messages": [
                    {"role": "system", "content": (
                        'Elige la siguiente lectura válida. Responde solo {"action":"nombre"}.'
                    )},
                    {"role": "user", "content": json.dumps({"stage": stage, "choices": choices})},
                ],
                "options": {"temperature": self.temperature},
            },
        )
        response = await send(self.http, request, self.timeout, operation=("Ollama", "proposal"))
        return json.loads(response.json()["message"]["content"])
