from dataclasses import dataclass, field

from .security.cas import CAS


@dataclass
class Handoff:
    """Dato opcional para el siguiente paso de una sesión MCP autenticada."""

    value: object | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Call:
    tool: str
    cas: CAS
    products: frozenset[str] = field(default=frozenset(), kw_only=True, repr=False)
    previous: object | None = field(default=None, kw_only=True, repr=False)
    handoff: Handoff = field(default_factory=Handoff, kw_only=True, repr=False)

    def permits(self, scope: str) -> bool:
        return self.cas.identity.permits(scope)
