from collections.abc import Awaitable, Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class FoundryClient:
    source = "foundry"
    generate: Callable[[tuple[str, ...]], Awaitable[str]]

    async def summarize(self, choices: tuple[str, ...]) -> str:
        return await self.generate(choices)
