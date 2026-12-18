"""Mock de un endpoint de chat compatible con OpenAI (estilo Azure AI Foundry) para desarrollo local.

Expone:

POST /v1/chat/completions
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(
    title="Mock Foundry Chat API", docs_url=None, redoc_url=None, openapi_url=None
)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[ChatMessage]


def _last_user_content(messages: list[ChatMessage]) -> str:
    for message in reversed(messages):
        if message.role == "user":
            return message.content
    return ""


def _build_summary(prompt: str) -> str:
    return f"Resumen generado localmente (mock-foundry) a partir de: {prompt}"


@app.post("/v1/chat/completions")
def create_chat_completion(request: ChatCompletionRequest) -> dict[str, Any]:
    content = _build_summary(_last_user_content(request.messages))
    return {
        "id": f"chatcmpl-mock-{uuid.uuid4().hex[:8]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": request.model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8003)
