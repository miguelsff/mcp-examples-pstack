from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from mcp_server.settings import Settings
from mcp_server.shared.context import Call
from mcp_server.shared.models.transaction import Claim, ClaimRequest, TransactionPair, Transactions, Verification
from mcp_server.shared.security.cas import CAS
from mcp_server.shared.tool import ToolDefinition

if TYPE_CHECKING:
    from mcp_server.shared.clients.bank_client import BankClient
    from mcp_server.shared.clients.payment_client import PaymentClient
    from mcp_server.shared.llm.client import LLMClient, Source


@dataclass(frozen=True)
class Resources:
    """Clientes configurados al arrancar; la identidad CAS se vincula en cada petición."""

    bank: Callable[[CAS, str], "BankClient"] | None
    payment: Callable[[CAS, str], "PaymentClient"] | None
    window: int | None
    llm: "LLMClient | None"


def configure(tool: ToolDefinition, settings: Settings, llm: "LLMClient | None") -> Resources:
    unknown = set(tool.requires) - {"bank", "payment", "window", "llm"}
    if unknown:
        raise ValueError(f"{tool.name}: unknown resource in requires: {', '.join(sorted(unknown))}")
    clients = settings.clients
    bank = payment = None
    if "bank" in tool.requires:
        try:
            from mcp_server.shared.clients.bank_client import BankClient
        except ImportError:
            raise ValueError(f"{tool.name}: bank_client is not installed") from None
        bank = partial(BankClient, url=str(clients.bank_url).rstrip("/"), timeout=clients.bank_timeout_seconds)
    if "payment" in tool.requires:
        try:
            from mcp_server.shared.clients.payment_client import PaymentClient
        except ImportError:
            raise ValueError(f"{tool.name}: payment_client is not installed") from None
        payment = partial(
            PaymentClient, url=str(clients.payment_url).rstrip("/"), timeout=clients.payment_timeout_seconds,
        )
    return Resources(
        bank, payment,
        settings.fraud.duplicate_window_seconds if "window" in tool.requires else None,
        llm if "llm" in tool.requires else None,
    )


@dataclass(frozen=True, repr=False)
class CheckedPayment:
    pair: TransactionPair
    evidence: Verification


@dataclass(frozen=True)
class DemoCall(Call):
    resources: Resources

    async def choose_summary(self, choices: tuple[str, ...]) -> tuple[str, "Source"]:
        from mcp_server.shared.llm.client import choose

        model = self.resources.llm
        assert model is not None
        return await choose(model, choices, self.cas.trace), model.source

    @property
    def window(self) -> int:
        assert self.resources.window is not None
        return self.resources.window

    @property
    def bank(self):
        assert self.resources.bank is not None
        return self.resources.bank(self.cas, self.tool)

    async def read_pair(self, pair: TransactionPair) -> Transactions:
        return await self.bank.transactions({}, pair)

    async def verify(self, pair: TransactionPair) -> Verification:
        previous = self.previous
        if self.tool == "summarize_case" and isinstance(previous, CheckedPayment) and previous.pair == pair:
            return previous.evidence
        assert self.resources.payment is not None
        evidence = await self.resources.payment(self.cas, self.tool).verify(pair)
        if self.tool == "verify_payment":
            self.handoff.value = CheckedPayment(pair, evidence)
        return evidence

    async def claim(self, request: ClaimRequest) -> Claim:
        return await self.bank.claim(request)
