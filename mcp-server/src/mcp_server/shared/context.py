from dataclasses import dataclass

from .security.cas import CAS


@dataclass(frozen=True)
class Call:
    tool: str
    cas: CAS

    def permits(self, scope: str) -> bool:
        return self.cas.identity.permits(scope)
