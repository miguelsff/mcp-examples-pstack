from typing import TYPE_CHECKING, Protocol

from mcp_server.shared.models.transaction import ClaimRequest, Model, TransactionPair, Transactions, Verification

if TYPE_CHECKING:
    from mcp_server.shared.llm.client import Source


class PaymentCheck(Protocol):
    async def verify(self, pair: TransactionPair) -> Verification: ...


class ClaimRegistration(Protocol):
    async def claim[T: Model](self, request: ClaimRequest, response: type[T]) -> T: ...


class CaseSummary(PaymentCheck, Protocol):
    @property
    def products(self) -> frozenset[str]: ...

    async def read_pair(self, pair: TransactionPair) -> Transactions: ...

    async def choose_summary(self, choices: tuple[str, ...]) -> tuple[str, "Source"]: ...
