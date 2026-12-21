from mcp_server.shared.context import Call

from .rules import find_duplicates
from .schemas import Candidates, Movements


async def handle(request: Movements, _call: Call, *, window: int) -> Candidates:
    return Candidates(candidates=find_duplicates(request.transactions, window))
