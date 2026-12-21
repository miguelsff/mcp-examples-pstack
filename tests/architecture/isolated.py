import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from secrets import token_urlsafe

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

HERE = Path(__file__).resolve().parent
SERVER = HERE.parents[1] / "mcp-server"
ISSUER = "http://127.0.0.1:8300/cas"
AUDIENCE = "http://127.0.0.1:8100/tools"


@dataclass(frozen=True)
class RunningServer:
    url: str
    key: rsa.RSAPrivateKey
    gateway: str
    events: Path

    def executions(self) -> list[str]:
        return self.events.read_text(encoding="utf-8").splitlines() if self.events.exists() else []


@pytest.fixture(scope="module")
def server(tmp_path_factory, registry):
    with run_server(tmp_path_factory.mktemp("isolated"), registry) as running:
        yield running


def prepare_server(root, registry, *, issuer=ISSUER, service=None):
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
    key, gateway, env = credentials(root, service=service)
    env.update(TEST_CATALOG=catalog, APP_PROFILE="test")
    return key, gateway, env


def credentials(root, *, service=None):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = root / "public.pem"
    public.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    gateway = token_urlsafe()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SERVER_", "FRAUD_", "MCP_"))}
    env.update(
        MCP_PUBLIC_KEY_FILE=str(public),
        MCP_GATEWAY_SERVER_TOKEN=gateway,
        MCP_SERVER_CAS_TOKEN=service or token_urlsafe(), MCP_AUDIENCE=AUDIENCE,
        TEST_REAL_CAS="1" if service else "0",
        OTEL_SDK_DISABLED="true", FASTMCP_CHECK_FOR_UPDATES="off",
    )
    return key, gateway, env


def run_server(root, registry, *, issuer=ISSUER, service=None):
    key, gateway, env = prepare_server(root, registry, issuer=issuer, service=service)
    return launch_server(root, key, gateway, env, python=sys.executable)


@contextmanager
def launch_server(root, key, gateway, env, *, python):
    with subprocess.Popen([python, "-I", HERE / "serve.py"], cwd=root, env=env) as process:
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
