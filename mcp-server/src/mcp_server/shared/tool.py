from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from pydantic import BaseModel

from .context import Call
from .errors import Failure
from .security.cas import CAS


@dataclass(frozen=True)
class Classification:
    """Información interna del equipo, no es una anotación MCP ni una política de acceso."""

    operation: Literal["read", "write"]
    sensitivity: Literal["public", "internal", "confidential", "restricted"]
    criticality: Literal["low", "medium", "high"]


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    title: str
    scope: str
    classification: Classification
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    handler: Callable[..., Awaitable[BaseModel]]
    annotations: dict[str, bool]
    consent_resource: Callable[..., dict] | None
    ownership_resource: Callable[..., dict] | None = None
    requires: tuple[str, ...] = ()

    async def execute(self, arguments: BaseModel, call: Call) -> BaseModel:
        if call.tool != self.name or not call.permits(self.scope):
            raise Failure("forbidden")
        if self.ownership_resource is not None:
            with call.cas.trace.step("Server", "ownership"):
                resource = self.ownership_resource(arguments)
                if not isinstance(resource, dict):
                    raise Failure("forbidden")
                call = replace(call, products=await call.cas.products(resource))
        with call.cas.trace.step("Server", "execute"):
            return await self.handler(arguments, call)


def tool[I: BaseModel, O: BaseModel, C: Call](
    name: str, description: str, scope: str, inputs: type[I], outputs: type[O],
    handler: Callable[[I, C], Awaitable[O]], *,
    classification: Classification, title: str, requires: tuple[str, ...] = (),
    consent_resource: Callable[[I], dict] | None = None,
    ownership_resource: Callable[[I], dict] | None = None, **annotations: bool,
) -> ToolDefinition:
    return ToolDefinition(
        name=name, description=description, title=title, scope=scope, input_model=inputs,
        output_model=outputs, handler=handler, annotations=annotations, consent_resource=consent_resource,
        ownership_resource=ownership_resource, classification=classification, requires=requires,
    )


@dataclass(frozen=True)
class Catalog:
    tools: Sequence[ToolDefinition]
    name: str = "MCP Server"
    context: Callable[[str, CAS], Call] = Call
    schema: Callable[[type[BaseModel]], dict] = lambda model: model.model_json_schema()
