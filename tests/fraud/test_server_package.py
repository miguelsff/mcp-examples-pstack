"""Run the installed Server outside the checkout, with external CAS, Gateway and bank."""
import asyncio
import json
import os
import subprocess
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from shutil import copyfile
from zipfile import ZipFile

import httpx
import pytest

from customer_stack import ROOT, chat_session, customer_services
from foundry_destination import configure, destination as destination
from isolated_stack import _stop

SERVER = ROOT / "mcp-server"


@dataclass(frozen=True)
class Installation:
    python: Path
    config: Path

    @property
    def command(self):
        return [self.python, "-I", "-m", "mcp_server.server"]


@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    root = tmp_path_factory.mktemp("delivery")
    assert not root.resolve().is_relative_to(ROOT)
    subprocess.run(["uv", "--offline", "build", "--wheel", SERVER, "--out-dir", root],
                   cwd=root, check=True)
    artifact, = root.glob("*.whl")
    return artifact


@pytest.fixture(scope="module")
def installed(wheel):
    root = wheel.parent

    def uv(*args):
        subprocess.run(["uv", "--offline", "--quiet", *args], cwd=root, check=True)

    uv("export", "--project", SERVER, "--locked", "--no-dev", "--no-emit-project",
       "--output-file", root / "runtime.txt")
    uv("venv", "--python", sys.executable, ".venv")
    python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    uv("pip", "sync", "--python", python, "runtime.txt")
    uv("pip", "install", "--python", python, wheel)
    uv("pip", "check", "--python", python)
    config = root / "settings"
    config.mkdir()
    for name in ("application.yaml", "application-local.yaml"):
        copyfile(SERVER / "config" / name, config / name)
    return Installation(python, config)


def test_only_server_code_and_runtime_dependencies_are_delivered(wheel, installed):
    forbidden = {
        "mcp_host", "mcp_gateway", "mocks", "tests", "inspector", "scripts",
        "notify_customer", "reverse_transaction", "notification_client.py", "advisor",
        "calculation.py", "operations.py", "foundry.py", "mock_foundry.py",
    }
    with ZipFile(wheel) as archive:
        assert "mcp_server/shared/llm/providers/mock_client.py" in archive.namelist()
        for member in archive.infolist():
            if member.is_dir():
                continue
            file = PurePosixPath(member.filename)
            if file.parts[0].endswith(".dist-info"):
                continue
            assert file.parts[0] == "mcp_server"
            assert forbidden.isdisjoint(file.parts), file
            assert file.suffix in {".py", ".md"}

    packages = json.loads(subprocess.check_output(
        ["uv", "--offline", "pip", "list", "--format", "json", "--python", installed.python],
        cwd=wheel.parent,
    ))
    names = {package["name"] for package in packages}
    assert "mcp-server" in names
    assert not any("editable_project_location" in package for package in packages)
    assert not names.intersection({
        "mcp-host", "mcp-gateway", "mcp-dev-mocks", "mcp-inspector", "mcp-server-example",
        "mcp-client-example", "fastapi", "pytest", "pytest-asyncio",
    })


def server_environment(config, port):
    env = {key: os.environ[key] for key in (
        "FRAUD_PUBLIC_KEY_FILE", "FRAUD_GATEWAY_SERVER_TOKEN", "FRAUD_SERVER_MOCKS_TOKEN",
        "FRAUD_MCP_AUDIENCE", "SERVER_SECURITY__CAS_URL", "SERVER_CLIENTS__BANK_URL",
        "SERVER_CLIENTS__PAYMENT_URL", "SERVER_LLM__MOCK_URL", "SYSTEMROOT", "TEMP", "TMP",
    ) if key in os.environ}
    env.update(APP_PROFILE="local", SERVER_CONFIG_DIR=str(config), SERVER_HTTP__PORT=str(port),
               FASTMCP_CHECK_FOR_UPDATES="off", OTEL_SDK_DISABLED="true")
    return env


async def wait_for_startup(proc, port):
    async with asyncio.timeout(30):
        while proc.poll() is None:
            try:
                _, writer = await asyncio.open_connection("127.0.0.1", port)
            except OSError:
                await asyncio.sleep(.1)
            else:
                writer.close()
                await writer.wait_closed()
                return
        pytest.fail("The installed Server stopped before startup")


@asynccontextmanager
async def start_server(installed, directory, port):
    directory.mkdir()
    env = server_environment(installed.config, port)
    with subprocess.Popen(installed.command, cwd=directory, env=env) as proc:
        try:
            await wait_for_startup(proc, port)
            yield
        finally:
            _stop(proc)


async def transactions(services, actor):
    async with services.host.connect(actor) as tools:
        answer = await tools.call("get_transactions", {})
        return [tx["transaction_id"] for tx in answer["transactions"]]


@pytest.mark.asyncio
async def test_nonlocal_simulator_is_rejected_at_startup(installed, tmp_path, monkeypatch):
    async with customer_services(tmp_path, monkeypatch) as (_, reservation):
        env = server_environment(installed.config, reservation.getsockname()[1])
        env["SERVER_LLM__MOCK_URL"] = "https://unlisted.example.test/foundry"
        result = subprocess.run(installed.command, cwd=tmp_path, env=env, capture_output=True, timeout=30)
        assert result.returncode != 0
        assert b"llm.mock_url must use loopback" in result.stderr
        assert b"ModuleNotFoundError" not in result.stderr


@pytest.mark.asyncio
async def test_same_claim_after_restarting_the_installed_server(installed, tmp_path, monkeypatch):
    pair = {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}
    reversed_pair = {"original_id": "MOV-1007", "disputed_id": "MOV-1002"}
    async with customer_services(tmp_path, monkeypatch) as (services, reservation):
        port = reservation.getsockname()[1]
        reservation.close()
        actor = await services.login("cliente-a")
        proof = await services.cas.consent(actor, pair)
        for run, selection in enumerate((pair, reversed_pair)):
            async with start_server(installed, tmp_path / f"claim-{run}", port):
                async with services.host.connect(actor, consent=proof) as tools:
                    claim = await tools.call("create_claim", {"pair": selection})
            assert claim == {"claim_id": "REC-0001", "status": "awaiting_confirmation"}
            assert services.ledger.claim_count == 1
        assert [p for p, _ in services.received].count("/bank/claims") == 2


@pytest.mark.asyncio
async def test_authorized_transactions_across_a_restart(installed, tmp_path, monkeypatch):
    async with customer_services(tmp_path, monkeypatch) as (services, reservation):
        port = reservation.getsockname()[1]
        reservation.close()
        actor = await services.login("cliente-a")
        async with start_server(installed, tmp_path / "first", port):
            async with httpx.AsyncClient(trust_env=False) as client:
                denied = await client.post(f"http://127.0.0.1:{port}/mcp", json={
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "get_transactions", "arguments": {}},
                })
            assert denied.status_code == 401
            assert denied.json() == {"code": "invalid_credentials"}
            assert not services.bank_reads
            assert await transactions(services, actor) == ["MOV-1002", "MOV-1007"]
            async with services.host.connect(actor) as tools:
                result = await tools.call("summarize_case", {
                    "pair": {"original_id": "MOV-1002", "disputed_id": "MOV-1007"},
                    "verification_id": "VER-0001",
                })
            assert result["source"] == "mock" and "una sola compra" in result["summary"].lower()
            assert len(services.summary_requests) == 1

        services.products["CUS-0001"] = {"CARD-0002"}
        services.products["CUS-0002"].clear()
        async with start_server(installed, tmp_path / "second", port):
            assert await transactions(services, actor) == [
                "MOV-2001", "MOV-2002", "MOV-2003", "MOV-2004",
            ]
        assert [tool for _, tool, _ in services.bank_reads] == [
            "get_transactions", "summarize_case", "get_transactions",
        ]


@pytest.mark.asyncio
async def test_same_installation_changes_one_model_yaml_at_a_time(
    installed, tmp_path, monkeypatch, destination,
):
    endpoint, requests, _ = destination
    server = replace(installed, config=tmp_path / "server")
    host = tmp_path / "host"
    async with customer_services(tmp_path, monkeypatch) as (services, reservation):
        monkeypatch.setenv("APP_PROFILE", "local")
        port = reservation.getsockname()[1]
        reservation.close()
        configure(server.config, "server", None)
        configure(host, "host", None)

        async def review(*, accept):
            async with chat_session(services, monkeypatch, host) as chat, chat() as client:
                reply = await client.post("/api/chat/messages", json={"text": "Me cobraron dos veces"})
                assert reply.status_code == 200
                proposal = reply.json()
                assert "una sola compra" in proposal["message"].lower() and "899.00" in proposal["message"]
                assert "create_claim" not in services.calls
                result = await client.post("/api/chat/consent", json={
                    "conversation_id": proposal["conversation_id"],
                    "proposal_id": proposal["proposal_id"], "accepted": accept,
                })
                assert result.status_code == 200
                if accept:
                    assert result.json()["result"]["claim_id"]
                else:
                    assert "result" not in result.json()

        async with start_server(server, tmp_path / "first", port):
            await review(accept=False)
            assert len(services.foundry_requests) == len(services.summary_requests) == 1
            assert not requests
            configure(host, "host", endpoint)
            await review(accept=False)
            assert [body["model"] for body in requests] == ["host-deployment"] * 4
            assert len(services.foundry_requests) == 1 and len(services.summary_requests) == 2

        configure(server.config, "server", endpoint)
        async with start_server(server, tmp_path / "second", port):
            await review(accept=True)
        assert [body["model"] for body in requests] == ["host-deployment"] * 8 + ["server-deployment"]
        assert len(services.foundry_requests) == 1 and len(services.summary_requests) == 2
        assert services.calls.count("create_claim") == 1
