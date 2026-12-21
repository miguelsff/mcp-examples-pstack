from dataclasses import dataclass
from typing import Literal

from cas.models import Pair

CONFIRMED_PAIR = Pair(original_id="MOV-1002", disputed_id="MOV-1007")


@dataclass(frozen=True)
class Evidence:
    pair: Pair
    verdict: Literal["confirmed", "distinct", "inconclusive"]
    verification_id: str | None = None

    def result(self) -> dict:
        if self.verification_id:
            return {"verdict": self.verdict, "verification_id": self.verification_id}
        return {"verdict": self.verdict}


def verify(pair: Pair) -> Evidence | None:
    try:
        return lookup(pair)
    except (TimeoutError, ConnectionError):
        return None


def lookup(pair: Pair) -> Evidence:
    if pair.ids == CONFIRMED_PAIR.ids:
        return Evidence(CONFIRMED_PAIR, "confirmed", "VER-0001")
    if pair.ids == {"MOV-2001", "MOV-2002"}:
        return Evidence(pair, "distinct", "VER-0002")
    return Evidence(pair, "inconclusive")
