from collections.abc import Callable

from fastmcp.server.dependencies import get_http_request
from fastmcp.tools import Tool, ToolResult
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from mcp_server.shared.context import Call
from mcp_server.shared.security.identity import Failure
from mcp_server.shared.tool import ToolDefinition


class RegisteredTool(Tool):
    definition: ToolDefinition = Field(exclude=True)

    async def run(self, arguments: dict) -> ToolResult:
        state = get_http_request().state
        call: Call = state.call
        if call.tool != self.name or not call.cas.identity.permits(self.definition.scope):
            state.error = "forbidden"
            return ToolResult(content="forbidden", is_error=True)
        try:
            result = await self.definition.handler(state.validated, call)
            return ToolResult(structured_content=result.model_dump(mode="json"))
        except Failure as error:
            state.error = error.code
            return ToolResult(content=error.code, is_error=True)


def adapt(definition: ToolDefinition, schema: Callable[[type[BaseModel]], dict]) -> RegisteredTool:
    return RegisteredTool(
        name=definition.name, title=definition.title, description=definition.description,
        parameters=schema(definition.input_model), output_schema=schema(definition.output_model),
        annotations=ToolAnnotations.model_validate(definition.annotations),
        definition=definition,
        auth=lambda _: get_http_request().state.call.cas.identity.permits(definition.scope),
    )
