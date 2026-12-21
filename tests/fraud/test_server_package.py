"""Run the installed Server outside the checkout, with external CAS, Gateway and bank."""
import json
import os
import socket
import subprocess
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from shutil import copyfile
from zipfile import ZipFile

import httpx
import pytest
import yaml

from customer_stack import ROOT, chat_session, customer_services
from foundry_destination import configure, destination as destination
from isolated import credentials
from isolated_stack import _stop
from server_process import server_environment, wait_for_startup
from wheel_install import build_wheel, install_wheel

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
    return build_wheel(SERVER, root)


@pytest.fixture(scope="module")
def installed(wheel):
    python = install_wheel(SERVER, wheel)
    config = wheel.parent / "settings"
    config.mkdir()
    for name in ("application.yaml", "application-local.yaml"):
        copyfile(SERVER / "config" / name, config / name)
    return Installation(python, config)


def test_only_server_code_and_runtime_dependencies_are_delivered(wheel, installed):
    forbidden = {
        "mcp_host", "mcp_gateway", "mocks", "tests", "inspector", "scripts",
        "calculation.py", "operations.py", "foundry.py",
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
        "mcp-host", "mcp-gateway", "mcp-dev-mocks", "mcp-inspector",
        "fastapi", "pytest", "pytest-asyncio",
    })


@pytest.mark.asyncio
async def test_installed_server_starts_directly_with_prod_yaml_and_external_credentials(installed, tmp_path):
    config = tmp_path / "settings"
    config.mkdir()
    copyfile(SERVER / "config/application.yaml", config / "application.yaml")
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    profile = "application-prod.yaml"
    data = yaml.safe_load((SERVER / "config" / profile).read_text(encoding="utf-8"))
    data.update(
        http={"host": "127.0.0.1", "port": port},
        security={"cas_url": "https://services.example.test/cas",
                  "allowed_hosts": ["services.example.test", "model.example.test"]},
        clients={"bank_url": "https://services.example.test/bank",
                 "payment_url": "https://services.example.test/payments"},
    )
    data["llm"]["foundry"] = {
        "endpoint": "https://model.example.test", "deployment": "test-summary",
    }
    (config / profile).write_text(yaml.safe_dump(data), encoding="utf-8")

    _, _, identity = credentials(tmp_path)
    env = {name: os.environ[name] for name in ("SYSTEMROOT", "TEMP", "TMP") if name in os.environ}
    env.update(
        APP_PROFILE="prod", SERVER_CONFIG_DIR=str(config),
        FRAUD_PUBLIC_KEY_FILE=identity["MCP_PUBLIC_KEY_FILE"],
        FRAUD_GATEWAY_SERVER_TOKEN=identity["MCP_GATEWAY_SERVER_TOKEN"],
        FRAUD_SERVER_MOCKS_TOKEN=identity["MCP_SERVER_CAS_TOKEN"],
        FRAUD_MCP_AUDIENCE="https://gateway.example.test/tools",
    )
    missing = subprocess.run(installed.command, cwd=tmp_path, env=env, capture_output=True, timeout=30)
    assert missing.returncode != 0
    assert b"summarize_case" in missing.stderr and b"SERVER_FOUNDRY_ACCESS_TOKEN" in missing.stderr

    env["SERVER_FOUNDRY_ACCESS_TOKEN"] = "test-only-foundry"
    with subprocess.Popen(installed.command, cwd=tmp_path, env=env) as process:
        try:
            await wait_for_startup(process, port)
            async with httpx.AsyncClient(trust_env=False) as client:
                response = await client.get(f"http://127.0.0.1:{port}/mcp")
            assert response.status_code == 401
            assert response.json() == {"code": "invalid_credentials"}
        finally:
            _stop(process)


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
async def test_delete_closes_an_open_sse_session_without_errors(installed, tmp_path, monkeypatch, capfd):
    async with customer_services(tmp_path, monkeypatch) as (services, reservation):
        port = reservation.getsockname()[1]
        reservation.close()
        actor = await services.login("cliente-a")
        async with (
            start_server(installed, tmp_path / "session", port),
            httpx.AsyncClient(trust_env=False) as client,
        ):
            session = await services.channel_session(client, actor)
            async with client.stream("GET", session.path, headers=session.headers) as stream:
                assert stream.status_code == 200
                assert stream.headers["content-type"].startswith("text/event-stream")
                closed = await client.delete(session.path, headers=session.headers)
                assert closed.status_code == 200
                await stream.aread()
            expired = await session.rpc("tools/list")
            assert expired.json()["error"] == {"code": -32003, "message": "forbidden"}
    errors = capfd.readouterr().err
    assert "Error in standalone SSE writer" not in errors
    assert "ClosedResourceError" not in errors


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
