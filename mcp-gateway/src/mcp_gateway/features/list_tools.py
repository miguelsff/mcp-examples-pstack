import asyncio

from fastapi import HTTPException

from mcp_gateway.features.call_tool import publications
from mcp_gateway.shared.clients import Policy
from mcp_gateway.shared.security import Identity


async def visible_tools(policy: Policy, identity: Identity, params: dict) -> set[str]:
    if params.keys() - {"cursor", "_meta"} or not isinstance(params.get("cursor", ""), str):
        raise HTTPException(422, "invalid_input")
    if identity.purpose == "session" and "tools:list" not in identity.scope.split(" "):
        raise HTTPException(403, "forbidden")
    tools = publications(policy.settings.publication_file)
    names = [name for name, rule in tools.items() if rule.granted(identity)]
    decisions = await asyncio.gather(*(policy.allows("list", name) for name in names))
    return {name for name, allowed in zip(names, decisions, strict=True) if allowed}


def filter_page(payload: dict, allowed: set[str]):
    result = payload.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
        raise HTTPException(502, "invalid_catalog")
    result["tools"] = [
        tool for tool in result["tools"]
        if isinstance(tool, dict) and isinstance(tool.get("name"), str) and tool["name"] in allowed
    ]
