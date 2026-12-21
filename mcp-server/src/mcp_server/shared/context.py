from dataclasses import dataclass, field

from .security.cas import CAS


@dataclass(frozen=True)
class Call:
    tool: str
    cas: CAS
    products: frozenset[str] = field(default=frozenset(), kw_only=True, repr=False)

    def permits(self, scope: str) -> bool:
        return self.cas.identity.permits(scope)
