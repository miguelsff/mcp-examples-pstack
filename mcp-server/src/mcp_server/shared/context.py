from dataclasses import dataclass

from .security.cas import CAS


@dataclass(frozen=True)
class Call:
    tool: str
    cas: CAS
