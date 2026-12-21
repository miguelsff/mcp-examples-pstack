from dataclasses import dataclass
from enum import Enum

import httpx
from pydantic import BaseModel, ConfigDict

from mcp_host.settings import LlmSettings
from mcp_host.shared.errors import Failure
from mcp_host.shared.llm.client import LLMClient
from mcp_host.shared.llm.factory import select_provider
from mcp_host.shared.llm.providers.mock_client import MockClient
from mcp_host.shared.llm.scenarios import Scenarios


class Stage(Enum):
    START = ("get_transactions",)
    TRANSACTIONS_LOADED = ("detect_duplicates",)
    PAIR_SELECTED = ("verify_payment",)
    PAYMENT_CHECKED = ("summarize_case",)


class Proposal(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)
    action: str


@dataclass(frozen=True)
class Agent:
    model: LLMClient | MockClient

    async def scenarios(self) -> Scenarios | None:
        if not isinstance(self.model, MockClient):
            return None
        try:
            return Scenarios.model_validate(await self.model.scenarios())
        except (ValueError, TypeError, RecursionError, httpx.HTTPError, TimeoutError):
            raise Failure("upstream_unavailable") from None

    async def propose(self, stage: Stage) -> str:
        if not isinstance(stage, Stage):
            raise Failure("forbidden")
        if isinstance(self.model, MockClient):
            # El escenario termina en la detección. Solo el flujo del caso selecciona el par.
            if stage not in (Stage.PAIR_SELECTED, Stage.PAYMENT_CHECKED):
                raise Failure("forbidden")
            return stage.value[0]
        try:
            raw = await self.model.propose(stage.name, stage.value)
            action = Proposal.model_validate(raw).action
        except (ValueError, KeyError, TypeError, RecursionError, httpx.HTTPError, TimeoutError):
            raise Failure("upstream_unavailable") from None
        if action not in stage.value:
            raise Failure("upstream_unavailable")
        return action


def build_agent(settings: LlmSettings, http: httpx.AsyncClient) -> Agent:
    return Agent(select_provider(settings, http))
