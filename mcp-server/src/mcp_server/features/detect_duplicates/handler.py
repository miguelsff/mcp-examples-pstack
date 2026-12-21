from mcp_server.features.context import DemoCall

from .rules import find_duplicates
from .schemas import Candidates, Movements


async def handle(request: Movements, call: DemoCall) -> Candidates:
    window = call.settings.fraud.duplicate_window_seconds
    return Candidates(candidates=find_duplicates(request.transactions, window))
