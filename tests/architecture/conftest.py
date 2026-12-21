import shutil
import time
from dataclasses import dataclass
from secrets import token_urlsafe

import httpx
import jwt
import pytest

from gateway import gateway as gateway
from isolated import AUDIENCE, HERE, ISSUER, server as server


@dataclass(frozen=True)
class Case:
    catalog: str
    name: str
    title: str
    description: str
    annotations: dict[str, bool]
    input_types: dict[str, str]
    output_types: dict[str, str]
    permissions: dict[str, str]
    arguments: dict
    expected: dict
    invalid: dict
    unregistered: tuple[str, dict]


@pytest.fixture(scope="module", params=[
    Case(
        catalog="first", name="add", title="Addition", description="Sum two integers.",
        annotations={"readOnlyHint": True, "openWorldHint": False},
        input_types={"left": "integer", "right": "integer"}, output_types={"value": "integer"},
        permissions={
            "authorized": "tools:list math:add",
            "denied": "tools:list math:multiply",
            "both": "tools:list math:add math:multiply",
        },
        arguments={"left": 2, "right": 5}, expected={"value": 7},
        invalid={"left": "2", "right": 5},
        unregistered=("multiply", {"multiplicand": 3, "multiplier": 4}),
    ),
    Case(
        catalog="second", name="multiply", title="Multiplication", description="Multiply two integers.",
        annotations={"readOnlyHint": True, "openWorldHint": False, "idempotentHint": True},
        input_types={"multiplicand": "integer", "multiplier": "integer"},
        output_types={"product": "integer"},
        permissions={
            "authorized": "tools:list math:multiply",
            "denied": "tools:list math:add",
            "both": "tools:list math:add math:multiply",
        },
        arguments={"multiplicand": 3, "multiplier": 4}, expected={"product": 12},
        invalid={"multiplicand": 3, "multiplier": False},
        unregistered=("add", {"left": 2, "right": 5}),
    ),
], ids=["addition", "multiplication"])
def case(request):
    return request.param


@pytest.fixture(scope="module")
def registry(case):
    def install(package):
        for filename in ("registry.py", "operations.py", "calculation.py"):
            shutil.copyfile(HERE / filename, package / filename)
        return case.catalog

    return install


class MCPClient:
    def __init__(self, http):
        self.http = http

    def rpc(self, method, **params):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if not method.startswith("notifications/"):
            body["id"] = 1
        return self.http.post("/mcp", json=body)

    def initialize(self):
        response = self.rpc("initialize", protocolVersion="2025-11-25", capabilities={},
                            clientInfo={"name": "test", "version": "1"})
        assert response.status_code == 200, response.text
        self.http.headers["MCP-Session-Id"] = response.headers["MCP-Session-Id"]
        assert self.rpc("notifications/initialized").status_code == 202

    def tools(self):
        return self.rpc("tools/list").json()["result"]["tools"]

    def call(self, name, arguments):
        return self.rpc("tools/call", name=name, arguments=arguments).json()


@pytest.fixture
def client(server, case, request):
    now = int(time.time())
    token = jwt.encode({
        "iat": now, "exp": now + 300, "iss": ISSUER, "aud": AUDIENCE, "sid": "session",
        "sub": "user", "role": "customer_claims", "jti": token_urlsafe(), "purpose": "session",
        "scope": case.permissions[getattr(request, "param", "authorized")],
    }, server.key, algorithm="RS256")
    headers = {
        "Authorization": "Bearer " + token, "X-Service-Authorization": server.gateway,
        "X-Attention-Id": "context", "Accept": "application/json, text/event-stream",
    }
    with httpx.Client(base_url=server.url, headers=headers, trust_env=False) as http:
        client = MCPClient(http)
        client.initialize()
        yield client
        http.delete("/mcp")
