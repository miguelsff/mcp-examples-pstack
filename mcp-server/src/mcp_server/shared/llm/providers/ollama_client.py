from dataclasses import dataclass

import httpx

from mcp_server.features.settings import OllamaSettings


@dataclass(frozen=True)
class OllamaClient:
    source = "ollama"
    config: OllamaSettings
    http: httpx.AsyncClient
    temperature: float
    timeout: float
    prompt: str

    async def summarize(self, choices: tuple[str, ...]) -> str:
        response = await self.http.post(
            str(self.config.base_url).rstrip("/") + "/api/chat",
            json={
                "model": self.config.model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": self.prompt},
                    {"role": "user", "content": "\n".join(choices)},
                ],
                "options": {"temperature": self.temperature},
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()["message"]["content"].strip()
