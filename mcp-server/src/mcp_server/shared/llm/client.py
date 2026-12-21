from typing import Literal, Protocol


class LLMClient(Protocol):
    source: Literal["mock", "ollama", "foundry"]

    async def summarize(self, choices: tuple[str, ...]) -> str: ...
