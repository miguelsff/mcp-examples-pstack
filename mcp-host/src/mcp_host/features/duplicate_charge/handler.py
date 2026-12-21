from asyncio import CancelledError
from secrets import token_urlsafe
from time import monotonic

from mcp_host.features.duplicate_charge.agent import Agent
from mcp_host.features.duplicate_charge.case import Case
from mcp_host.features.duplicate_charge.review import PendingSelection, Review, investigate
from mcp_host.features.duplicate_charge.schemas import Claim, invoke
from mcp_host.shared.errors import Failure
from mcp_host.shared.identity import Identity

PROPOSAL_SECONDS = 120


class CaseBook:
    def __init__(self, identity: Identity, cas, gateway, agent: Agent):
        self.identity = identity
        self.cas = cas
        self.gateway = gateway
        self.agent = agent
        self._cases: dict[str, Case] = {}
        self._claim_pairs: dict[str, frozenset[str]] = {}

    def _case(self, conversation_id: str) -> Case:
        case = self._cases.get(conversation_id)
        if case is None:
            raise Failure("not_found")
        if case.status == "proposed" and monotonic() >= case.expires_at:
            case.status = "expired"
        return case

    async def message(self, text: str, conversation_id: str | None = None) -> dict:
        start = None
        if conversation_id is None:
            conversation_id = token_urlsafe(24)
        else:
            case = self._case(conversation_id)
            if case.pending:
                start = case.pending
            elif case.status not in ("expired", "declined", "no_candidates", "examples", "read_complete"):
                return case.public(conversation_id)

        if start is None and (catalog := await self.agent.scenarios()):
            start = catalog.find(text)
            if start is None:
                case = Case("examples")
                self._cases[conversation_id] = case
                return case.public(conversation_id) | {"examples": catalog.messages}

        async with self.gateway.connect(self.identity) as tools:
            review = await investigate(self.agent, tools, text, start)
            can_register = tools.allows("create_claim")
        if isinstance(review, PendingSelection):
            case = Case("needs_purchase_details", pending=review)
        elif isinstance(review, Review) and (
            not can_register or review.evidence.verdict != "confirmed"
        ):
            case = Case("summarized", review)
        elif isinstance(review, Review):
            case = Case(
                "proposed", review,
                proposal_id=token_urlsafe(24), expires_at=monotonic() + PROPOSAL_SECONDS,
            )
        else:
            case = Case(review)
        self._cases[conversation_id] = case
        return case.public(conversation_id)

    async def consent(self, conversation_id: str, proposal_id: str, accepted: bool) -> dict:
        case = self._case(conversation_id)
        if case.status != "proposed" or case.proposal_id != proposal_id or case.review is None:
            raise Failure("proposal_stale")
        if type(accepted) is not bool:
            raise Failure("invalid_input")
        if not accepted:
            case.status = "declined"
            return case.public(conversation_id)

        case.status = "registering"
        args = case.review.registration()
        try:
            proof = await self.cas.consent(self.identity, args["pair"])
            async with self.gateway.connect(self.identity, consent=proof) as tools:
                if monotonic() >= case.expires_at:
                    raise Failure("proposal_stale")
                claim = await invoke(tools, "create_claim", args, Claim)
            pair = case.review.candidate.pair.ids
            if self._claim_pairs.setdefault(claim.claim_id, pair) != pair:
                raise Failure("outcome_unknown")
            case.claim_id = claim.claim_id
            case.status = claim.status
        except Failure as error:
            case.status = "registration_unknown" if error.code == "outcome_unknown" else "expired"
            raise
        except CancelledError:
            case.status = "registration_unknown"
            raise
        return case.public(conversation_id)
