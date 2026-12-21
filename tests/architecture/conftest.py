import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from secrets import token_urlsafe

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from gateway import gateway as gateway

HERE = Path(__file__).resolve().parent
SERVER = HERE.parents[1] / "mcp-server"
ISSUER = "http://127.0.0.1:8300/cas"
AUDIENCE = "http://127.0.0.1:8100/tools"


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


@dataclass(frozen=True)
class RunningServer:
    url: str
    key: rsa.RSAPrivateKey
    gateway: str
    events: Path

    def executions(self) -> list[str]:
        return self.events.read_text(encoding="utf-8").splitlines() if self.events.exists() else []


@pytest.fixture(scope="module")
def registry(case):
    def install(package):
        for filename in ("registry.py", "operations.py", "calculation.py"):
            shutil.copyfile(HERE / filename, package / filename)
        return case.catalog

    return install


@pytest.fixture(scope="module")
def server(tmp_path_factory, registry):
    with run_server(tmp_path_factory.mktemp("isolated"), registry) as running:
        yield running


@contextmanager
def run_server(root, registry, *, issuer=ISSUER, service=None):
    package = root / "src/mcp_server"
    shutil.copytree(
        SERVER / "src/mcp_server", package,
        ignore=shutil.ignore_patterns("features", "clients", "models", "llm", "registry.py", "__pycache__"),
    )
    catalog = registry(package)
    config = root / "config"
    config.mkdir()
    (config / "application.yaml").write_text(
        "http: {host: 127.0.0.1, port: 8200, path: /mcp}\n", encoding="utf-8",
    )
    (config / "application-test.yaml").write_text(
        f"security: {{cas_url: '{issuer}'}}\n", encoding="utf-8",
    )
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = root / "public.pem"
    public.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    gateway = token_urlsafe()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SERVER_", "FRAUD_", "MCP_"))}
    env.update(
        TEST_CATALOG=catalog, APP_PROFILE="test", MCP_PUBLIC_KEY_FILE=str(public),
        MCP_GATEWAY_SERVER_TOKEN=gateway,
        MCP_SERVER_CAS_TOKEN=service or token_urlsafe(), MCP_AUDIENCE=AUDIENCE,
        TEST_REAL_CAS="1" if service else "0",
        OTEL_SDK_DISABLED="true", FASTMCP_CHECK_FOR_UPDATES="off",
    )
    with subprocess.Popen([sys.executable, "-I", HERE / "serve.py"], cwd=root, env=env) as process:
        try:
            deadline = time.monotonic() + 30
            port = root / "port"
            while not port.exists() or not port.stat().st_size:
                if process.poll() is not None or time.monotonic() > deadline:
                    pytest.fail("The isolated MCP server did not start")
                time.sleep(0.05)
            yield RunningServer(f"http://127.0.0.1:{port.read_text()}", key, gateway, root / "events.log")
        finally:
            process.terminate()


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
        "sub": "user", "role": "advisor", "jti": token_urlsafe(), "purpose": "session",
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
