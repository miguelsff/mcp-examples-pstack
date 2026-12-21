from asyncio import CancelledError
from secrets import token_urlsafe
from time import monotonic
from weakref import WeakValueDictionary

from mcp_host.features.duplicate_charge.agent import Agent
from mcp_host.features.duplicate_charge.case import Case, ClaimResult
from mcp_host.features.duplicate_charge.review import PendingSelection, Review, investigate
from mcp_host.features.duplicate_charge.schemas import Claim, Notification, Receipt, invoke
from mcp_host.shared.errors import Failure, LostConfirmationReply
from mcp_host.shared.identity import Identity

PROPOSAL_SECONDS = 120


class ActiveClaims:
    def __init__(self):
        self._results = WeakValueDictionary()

    def bind(self, identity: Identity, review: Review, claim: Claim) -> ClaimResult:
        # Solo se comparte el resultado después de que el banco reconoce el mismo reclamo.
        stage = "awaiting_confirmation" if claim.status == "reversed" else claim.status
        key = (identity.subject, identity.attention_id, claim.claim_id, stage,
               review.candidate.pair.ids, review.amount, review.charge.currency)
        result = self._results.get(key)
        if result is None or (result.receipt and claim.status != "reversed"):
            result = ClaimResult()
            self._results[key] = result
        return result


class CaseBook:
    def __init__(self, identity: Identity, cas, gateway, agent: Agent, active: ActiveClaims | None = None):
        self.active = active or ActiveClaims()
        self.identity = identity
        self.cas = cas
        self.gateway = gateway
        self.agent = agent
        self._cases: dict[str, Case] = {}
        self._claims: dict[str, Case] = {}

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
                case.follow_up = self.identity.advisor
                return case.public(conversation_id)

        if start is None and (catalog := await self.agent.scenarios()):
            start = catalog.find(text)
            if start is None:
                case = Case(conversation_id, "examples")
                self._cases[conversation_id] = case
                return case.public(conversation_id) | {"examples": catalog.messages}

        async with self.gateway.connect(self.identity) as tools:
            review = await investigate(self.agent, tools, text, start)
            can_register = tools.allows("create_claim")
        if isinstance(review, PendingSelection):
            case = Case(conversation_id, "needs_purchase_details", pending=review)
        elif isinstance(review, Review) and (
            not can_register or (not self.identity.advisor and review.evidence.verdict != "confirmed")
        ):
            case = Case(conversation_id, "summarized", review)
        elif isinstance(review, Review):
            case = Case(
                conversation_id, "proposed", review,
                proposal_id=token_urlsafe(24), expires_at=monotonic() + PROPOSAL_SECONDS,
            )
        else:
            case = Case(conversation_id, review)
        self._cases[conversation_id] = case
        return case.public(conversation_id)

    def panel(self, conversation_id: str) -> dict:
        return self._case(conversation_id).panel(conversation_id)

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
            case = self._register(case, claim)
        except Failure as error:
            case.status = "registration_unknown" if error.code == "outcome_unknown" else "expired"
            raise
        except CancelledError:
            case.status = "registration_unknown"
            raise
        if self.identity.advisor and case.status in ("resolved_no_duplicate", "pending_review"):
            await self._notify(case)
        return case.public(conversation_id)

    def _register(self, proposal: Case, claim: Claim) -> Case:
        # Keep one authoritative state and one actionable panel per bank claim.
        case = self._claims.get(claim.claim_id, proposal)
        if case.review is None or proposal.review is None:
            raise Failure("outcome_unknown")
        if case.review.candidate.pair.ids != proposal.review.candidate.pair.ids:
            raise Failure("outcome_unknown")
        if (case.status == "reversed" or case.result.receipt) and claim.status != "reversed":
            raise Failure("outcome_unknown")
        case.result = self.active.bind(self.identity, proposal.review, claim)
        if case.status != claim.status:
            case.deferred = False
        if claim.status == "reversed" or case.confirmation == "stale":
            case.confirmation = None
        case.status = claim.status
        case.follow_up = False
        case.claim_id = claim.claim_id
        case.owner = proposal.owner
        case.review = proposal.review
        self._cases[case.owner] = self._claims[claim.claim_id] = case
        return case

    def _reversible(self, claim_id: str) -> Case:
        case = self._claims.get(claim_id)
        if case is None:
            raise Failure("not_found")
        if not case.can_confirm:
            raise Failure("claim_not_reversible")
        return case

    async def defer(self, claim_id: str) -> dict:
        case = self._reversible(claim_id)
        case.deferred = True
        return case.panel(case.owner)

    async def confirm(self, claim_id: str) -> dict:
        case = self._reversible(claim_id)
        review = case.review
        if review is None:
            raise Failure("claim_not_reversible")
        case.confirmation = "in_flight"
        try:
            approval = await self.cas.confirmation(self.identity, claim_id)
            receipt = await self._redeem(approval, claim_id)
            if (receipt.amount, receipt.currency) != (review.amount, review.charge.currency):
                raise Failure("outcome_unknown")
        except Failure as error:
            if error.code == "claim_not_reversible":
                case.confirmation = "stale"
            elif error.code == "outcome_unknown":
                case.confirmation = "outcome_unknown"
            else:
                case.confirmation = None
            raise
        except CancelledError:
            case.confirmation = "outcome_unknown"
            raise

        if case.result.receipt and case.result.receipt != receipt:
            raise Failure("outcome_unknown")
        case.result.receipt = receipt
        case.status = "reversed"
        case.confirmation = None
        case.deferred = False
        await self._notify(case)
        return case.panel(case.owner)

    async def _redeem(self, approval: str, claim_id: str) -> Receipt:
        async def send():
            async with self.gateway.connect(self.identity, confirmation=approval) as tools:
                return await invoke(tools, "reverse_transaction", {"claim_id": claim_id}, Receipt)

        try:
            return await send()
        except LostConfirmationReply:
            # Con la misma aprobación consumida CAS solo permite recuperar la constancia.
            try:
                return await send()
            except Failure:
                raise Failure("outcome_unknown") from None

    async def _notify(self, case: Case) -> None:
        result = case.result
        if result.notification_status:
            return
        result.notification_status = "outcome_unknown"
        try:
            async with self.gateway.connect(self.identity) as tools:
                await invoke(tools, "notify_customer", {"claim_id": case.claim_id}, Notification)
            result.notification_status = "sent"
        except Failure as error:
            if error.code != "outcome_unknown":
                result.notification_status = "failed"
