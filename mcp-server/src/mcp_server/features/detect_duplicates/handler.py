from mcp_server.shared.context import Call

from .rules import find_duplicates
from .schemas import Candidates, Movements


async def handle(request: Movements, call: Call) -> Candidates:
    window = call.settings.fraud.duplicate_window_seconds
    return Candidates(candidates=find_duplicates(request.transactions, window))
