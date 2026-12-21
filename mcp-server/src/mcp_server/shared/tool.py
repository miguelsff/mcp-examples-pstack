from collections.abc import Awaitable, Callable

from fastmcp.server.dependencies import get_http_request
from fastmcp.tools import Tool, ToolResult
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from .context import Call
from .security.identity import Failure


def schema(model: type[BaseModel]) -> dict:
    document = model.model_json_schema()
    definitions = document.pop("$defs", {})
    aliases = {"TransactionPair": "pair", "Transaction": "transaction"}

    def clean(node: dict):
        if "$ref" in node:
            key = node["$ref"].split("/")[-1]
            if key in aliases:
                node["$ref"] = "#/$defs/" + aliases[key]
            else:
                node.pop("$ref")
                node.update(definitions[key])
        node.pop("title", None)
        for child in node.values():
            if isinstance(child, dict):
                clean(child)

    clean(document)
    if shared := {aliases[k]: v for k, v in definitions.items() if k in aliases}:
        clean(shared)
        document["$defs"] = shared
    document["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    return document


class FraudTool(Tool):
    scope: str = Field(exclude=True)
    input_model: type[BaseModel] = Field(exclude=True)
    handler: Callable[..., Awaitable[BaseModel]] = Field(exclude=True)

    async def run(self, arguments: dict) -> ToolResult:
        state = get_http_request().state
        call: Call = state.call
        if call.tool != self.name or not call.cas.identity.permits(self.scope):
            state.error = "forbidden"
            return ToolResult(content="forbidden", is_error=True)
        try:
            result = await self.handler(state.validated, call)
            return ToolResult(structured_content=result.model_dump(mode="json"))
        except Failure as error:
            state.error = error.code
            return ToolResult(content=error.code, is_error=True)


def tool[I: BaseModel, O: BaseModel](
    name: str, description: str, scope: str, inputs: type[I], outputs: type[O],
    handler: Callable[[I, Call], Awaitable[O]], **annotations: bool,
) -> FraudTool:
    return FraudTool(
        name=name, description=description, scope=scope,
        parameters=schema(inputs), output_schema=schema(outputs),
        annotations=ToolAnnotations(**annotations),
        input_model=inputs, handler=handler,
        auth=lambda _: get_http_request().state.call.cas.identity.permits(scope),
    )
