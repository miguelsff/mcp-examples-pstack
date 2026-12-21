from typing import Protocol

from .rules import find_duplicates
from .schemas import Candidates, Movements


class Detection(Protocol):
    @property
    def window(self) -> int: ...


async def handle(request: Movements, call: Detection) -> Candidates:
    return Candidates(candidates=find_duplicates(request.transactions, call.window))
