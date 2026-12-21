import re
from dataclasses import dataclass
from typing import Literal

from mcp_host.features.duplicate_charge.agent import Agent, Stage
from mcp_host.features.duplicate_charge.schemas import (
    Candidate, Candidates, Summary, Transaction, Transactions, Verification, invoke,
)
from mcp_host.shared.errors import Failure
from mcp_host.shared.llm.scenarios import Scenario

# MCP carries only the opaque card ID. These labels belong to the local demo.
_MASKS = {"CARD-0001": "•••• 4521", "CARD-0002": "•••• 6184"}


@dataclass(frozen=True, repr=False)
class PendingSelection:
    movements: Transactions
    found: Candidates


@dataclass(frozen=True)
class Review:
    candidate: Candidate
    original: Transaction
    charge: Transaction
    evidence: Verification
    report: Summary

    @property
    def amount(self) -> str:
        return self.charge.amount.removeprefix("-")

    @property
    def card(self) -> str:
        return _MASKS.get(self.charge.card_id, "••••")

    def registration(self) -> dict:
        args = {"pair": self.candidate.pair.model_dump(), "summary": self.report.summary}
        if self.evidence.verification_id:
            args["verification_id"] = self.evidence.verification_id
        return args

    def panel(self) -> dict:
        return {
            "pair": self.candidate.pair.model_dump(),
            "transactions": [
                {"transaction_id": tx.transaction_id, "posted_at": tx.posted_at}
                for tx in (self.original, self.charge)
            ],
            "seconds_apart": self.candidate.seconds_apart,
            "merchant_name": self.charge.merchant_name,
            "masked_card": self.card,
            "amount": self.amount,
            "currency": self.charge.currency,
            "verdict": self.evidence.verdict,
            "summary": self.report.summary,
            "source": self.report.source,
        }


def select(
    text: str, movements: Transactions, candidates: list[Candidate],
) -> list[tuple[Candidate, Transaction, Transaction]]:
    # The chat can disambiguate amounts, never supply a pair or a credit.
    amounts = {
        f"{major}.{minor or '00'}"
        for major, minor in re.findall(r"(?<![\w.,])([0-9]+)(?:[.,]([0-9]{2}))?(?!\w)", text)
    }
    by_id = {item.transaction_id: item for item in movements.transactions}
    matches = []
    for candidate in candidates:
        pair = candidate.pair
        if len(pair.ids) != 2 or not pair.ids <= by_id.keys():
            raise Failure("upstream_unavailable")
        original, charge = by_id[pair.original_id], by_id[pair.disputed_id]
        if (
            original.status != "posted" or charge.status != "posted"
            or not charge.amount.startswith("-") or charge.amount == "-0.00"
            or (original.amount, original.currency, original.card_id, original.merchant_id)
            != (charge.amount, charge.currency, charge.card_id, charge.merchant_id)
        ):
            raise Failure("upstream_unavailable")
        if len(candidates) == 1 or charge.amount[1:] in amounts:
            matches.append((candidate, original, charge))
    return matches


async def initial_reads(scenario: Scenario, tools) -> dict[str, dict]:
    if any(step.name in {"verify_payment", "summarize_case"} or not tools.allows_read(step.name)
           for step in scenario.tools):
        raise Failure("forbidden")
    results: dict[str, dict] = {}
    for step in scenario.tools:
        if (step.name == "detect_duplicates"
                and step.arguments.get("transactions") != "${get_transactions.transactions}"):
            raise Failure("upstream_unavailable")
        results[step.name] = await tools.read(step.name, step.resolve(results))
    return results


async def investigate(
    agent: Agent, tools, text: str, start: Scenario | PendingSelection | None,
) -> Review | PendingSelection | Literal["no_candidates", "read_complete"]:
    if isinstance(start, PendingSelection):
        movements, found = start.movements, start.found
    elif start is None:
        action = await agent.propose(Stage.START)
        movements = await invoke(tools, action, {}, Transactions)
        action = await agent.propose(Stage.TRANSACTIONS_LOADED)
        found = await invoke(tools, action, movements.model_dump(), Candidates)
    else:
        results = await initial_reads(start, tools)
        if "detect_duplicates" not in results:
            return "read_complete"
        try:
            movements = Transactions.model_validate(results["get_transactions"])
            found = Candidates.model_validate(results["detect_duplicates"])
        except (KeyError, ValueError):
            raise Failure("upstream_unavailable") from None
    if not found.candidates:
        return "no_candidates"
    matches = select(text, movements, found.candidates)
    if len(matches) != 1:
        return PendingSelection(movements, found)
    candidate, original, charge = matches[0]
    args = {"pair": candidate.pair.model_dump()}
    action = await agent.propose(Stage.PAIR_SELECTED)
    try:
        evidence = await invoke(tools, action, args, Verification)
    except Failure as error:
        if error.code != "upstream_unavailable":
            raise
        evidence = Verification(verdict="inconclusive")
    if evidence.verdict != "inconclusive" and evidence.verification_id:
        args = {**args, "verification_id": evidence.verification_id}
    else:
        evidence = Verification(verdict="inconclusive")
    action = await agent.propose(Stage.PAYMENT_CHECKED)
    report = await invoke(tools, action, args, Summary)
    return Review(candidate, original, charge, evidence, report)
