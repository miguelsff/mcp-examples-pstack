from typing import Protocol


class LLMClient(Protocol):
    async def propose(self, stage: str, choices: tuple[str, ...]) -> object: ...
