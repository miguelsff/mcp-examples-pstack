from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import ClassVar, Literal


@dataclass(frozen=True)
class FoundryClient:
    source: ClassVar[Literal["foundry"]] = "foundry"
    generate: Callable[[tuple[str, ...]], Awaitable[str]]

    async def summarize(self, choices: tuple[str, ...], *, request_id: str) -> str:
        return await self.generate(choices)
