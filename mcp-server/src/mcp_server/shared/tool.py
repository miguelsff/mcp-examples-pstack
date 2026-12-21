from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel

from .context import Call
from .security.cas import CAS


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    title: str | None
    scope: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    handler: Callable[..., Awaitable[BaseModel]]
    annotations: dict[str, bool]
    consent_pair: Callable[..., dict] | None


def tool[I: BaseModel, O: BaseModel, C: Call](
    name: str, description: str, scope: str, inputs: type[I], outputs: type[O],
    handler: Callable[[I, C], Awaitable[O]], *,
    title: str | None = None, consent_pair: Callable[[I], dict] | None = None, **annotations: bool,
) -> ToolDefinition:
    return ToolDefinition(name, description, title, scope, inputs, outputs, handler, annotations, consent_pair)


@dataclass(frozen=True)
class Catalog:
    tools: Sequence[ToolDefinition]
    context: Callable[[str, CAS], Call] = Call
    schema: Callable[[type[BaseModel]], dict] = lambda model: model.model_json_schema()
