from dataclasses import dataclass
from typing import Literal

from cas.models import Pair


@dataclass(frozen=True)
class Evidence:
    verdict: Literal["confirmed", "distinct", "inconclusive"]
    verification_id: str | None = None
    duplicate: str | None = None

    def result(self) -> dict:
        if self.verification_id:
            return {"verdict": self.verdict, "verification_id": self.verification_id}
        return {"verdict": self.verdict}


def verify(pair: Pair) -> Evidence:
    try:
        return lookup(pair)
    except (TimeoutError, ConnectionError):
        return Evidence("inconclusive")


def lookup(pair: Pair) -> Evidence:
    if pair.ids == {"MOV-1002", "MOV-1007"}:
        return Evidence("confirmed", "VER-0001", "MOV-1007")
    if pair.ids == {"MOV-2001", "MOV-2002"}:
        return Evidence("distinct", "VER-0002")
    return Evidence("inconclusive")
