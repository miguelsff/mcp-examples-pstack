"""El IDE controla el Server incluso al terminar el entorno local."""
import json
import os
import shutil
import socket
import subprocess
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

import httpx
import pytest

from dev.demo_config import FIXTURES
from local_stack import MESSAGES, PYTHON, ROOT, chat, environment, launcher, select_model, verify_destinations

QUESTION = {"text": "Me cobraron dos veces"}


@contextmanager
def external_server(tmp_path, announced, source=None):
    address = ("127.0.0.1", httpx.URL(announced["Server"]).port)
    env = environment(tmp_path)
    if source:
        env["PYTHONPATH"] += os.pathsep + str(source)
    with subprocess.Popen(
        [PYTHON, "-m", "dev.server", announced["IDE"]], cwd=ROOT, env=env,
    ) as process:
        try:
            deadline = time.monotonic() + 45
            while True:
                with socket.socket() as probe:
                    probe.settimeout(.15)
                    if probe.connect_ex(address) == 0:
                        break
                if process.poll() is not None or time.monotonic() >= deadline:
                    pytest.fail("El servidor del IDE no inició")
            yield process
        finally:
            process.terminate()
            process.wait(10)


def steps(response):
    return {(component, operation, outcome) for component, operation, _, outcome
            in json.loads(response.headers["X-Trace-Steps"])}


def listener_pids(announced):
    # Identificar la escucha por ambos extremos; el estado de netstat se traduce con Windows.
    endpoints = {httpx.URL(announced[name]).netloc.decode(): name for name in ("Chat", "Gateway", "CAS")}
    output = subprocess.check_output(["netstat.exe", "-ano", "-p", "TCP"])
    pids = {}
    for line in output.decode("ascii", errors="ignore").splitlines():
        fields = line.split()
        if len(fields) == 5 and fields[1] in endpoints and fields[2] == "0.0.0.0:0":
            pids[endpoints[fields[1]]] = int(fields[4])
    assert len(set(pids.values())) == 3
    return pids


def test_gateway_starts_first_and_discovers_server_on_demand(tmp_path, monkeypatch):
    monkeypatch.delenv("SERVER_CONFIG_DIR", raising=False)
    keys = [FIXTURES / name for name in ("cas-private.pem", "cas-public.pem")]
    timestamps = [key.stat().st_mtime_ns for key in keys]
    with launcher(tmp_path, "dev") as (service, announced):
        config = json.loads(Path(announced["IDE"]).read_text(encoding="utf-8"))
        assert Path(config["FRAUD_PUBLIC_KEY_FILE"]) == keys[1]
        assert sorted((tmp_path / "pem-consumers.txt").read_text().splitlines()) == [
            "mcp-gateway FRAUD_PUBLIC_KEY_FILE cas-public.pem",
            "mocks FRAUD_PRIVATE_KEY_FILE cas-private.pem",
        ]
        with chat(service, "cliente-a") as browser:
            before = listener_pids(announced)
            absent = browser.post(MESSAGES, json=QUESTION)
            assert absent.status_code == 503
            assert absent.json() == {"code": "upstream_unavailable"}
            assert ("Gateway", "forward", "error") in steps(absent)
            monkeypatch.setenv("SERVER_CONFIG_DIR", str(tmp_path / "obsolete"))
            with external_server(tmp_path, announced):
                reply = browser.post(MESSAGES, json=QUESTION).raise_for_status()
                assert ("Gateway", "tools/list", "ok") in steps(reply)
                assert ("Server", "execute get_transactions", "ok") in steps(reply)
                assert reply.json()["proposal_id"]
                assert listener_pids(announced) == before
    verify_destinations(tmp_path, announced)
    assert [key.stat().st_mtime_ns for key in keys] == timestamps


def without_registration(directory):
    project = ROOT / "mcp-server"
    source = shutil.copytree(
        project / "src", directory / "src", ignore=shutil.ignore_patterns("__pycache__", "create_claim"),
    )
    shutil.copytree(project / "config", directory / "config")
    registry = source / "mcp_server" / "registry.py"
    lines = registry.read_text(encoding="utf-8").splitlines(keepends=True)
    removed = {"from .features.create_claim.tool import create_claim", "create_claim,"}
    registry.write_text("".join(line for line in lines if line.strip() not in removed), encoding="utf-8")
    return source


def accept(browser, proposal):
    return browser.post("/api/chat/consent", json={
        "conversation_id": proposal["conversation_id"],
        "proposal_id": proposal["proposal_id"],
        "accepted": True,
    })


def test_restart_updates_catalog_preserves_bank_and_spares_external_server(tmp_path):
    reduced = without_registration(tmp_path)
    with ExitStack() as ide:
        with launcher(tmp_path, "dev") as (service, announced):
            original = listener_pids(announced)
            with chat(service, "cliente-a") as browser:
                with external_server(tmp_path, announced):
                    proposal = browser.post(MESSAGES, json=QUESTION).raise_for_status().json()
                    first = accept(browser, proposal).raise_for_status()
                    assert first.json()["result"] == {"claim_id": "REC-0001"}
                    pending = browser.post(MESSAGES, json=QUESTION).raise_for_status().json()

                with external_server(tmp_path, announced, reduced):
                    denied = accept(browser, pending)
                    assert denied.status_code == 403
                    assert ("Host", "catalog", "denied") in steps(denied)
                    summary = browser.post(MESSAGES, json={
                        **QUESTION, "conversation_id": pending["conversation_id"],
                    }).raise_for_status()
                    assert ("Gateway", "tools/list", "ok") in steps(summary)
                    assert ("Server", "execute summarize_case", "ok") in steps(summary)
                    assert "proposal_id" not in summary.json()
                    assert listener_pids(announced) == original

                server = ide.enter_context(external_server(tmp_path, announced))
                again = browser.post(MESSAGES, json=QUESTION).raise_for_status().json()
                repeat = accept(browser, again).raise_for_status()
                assert ("Bank", "claims:create", "ok") in steps(repeat)
                assert repeat.json()["result"] == first.json()["result"]
            assert listener_pids(announced) == original
        assert server.poll() is None
        response = httpx.get(announced["Server"], trust_env=False, timeout=3)
        assert response.status_code == 401
        assert response.json() == {"code": "invalid_credentials"}
    verify_destinations(tmp_path, announced, processes=7)


def test_ide_rejects_a_file_other_than_the_server_config(tmp_path):
    wrong = tmp_path / "ajeno.json"
    wrong.write_text('{"cliente-a": "no-mostrar"}')
    result = subprocess.run(
        [PYTHON, "-m", "dev.server", wrong], cwd=ROOT, env=environment(tmp_path), timeout=10, capture_output=True,
    )
    assert result.returncode == 2
    assert b"ruta IDE" in result.stderr and b"no-mostrar" not in result.stderr


@pytest.mark.parametrize("provider,variable", [
    ("openai", "SERVER_OPENAI_API_KEY"),
    ("foundry", "SERVER_FOUNDRY_ACCESS_TOKEN"),
])
def test_ide_gets_external_credential_from_its_own_environment(tmp_path, monkeypatch, provider, variable):
    server_config = select_model(tmp_path, monkeypatch, "server", provider)
    monkeypatch.setenv(variable, "test-only-launcher")
    with launcher(tmp_path, "dev") as (_, announced):
        config = Path(announced["IDE"]).read_text(encoding="utf-8")
        assert Path(json.loads(config)["SERVER_CONFIG_DIR"]) == server_config
        monkeypatch.delenv("SERVER_CONFIG_DIR")
        assert "test-only-launcher" not in config
        assert "OPENAI_API_KEY" not in config and "FOUNDRY_ACCESS_TOKEN" not in config
        assert not (tmp_path / "key-recipients.txt").exists()
        monkeypatch.delenv(variable)
        result = subprocess.run(
            [PYTHON, "-m", "dev.server", announced["IDE"]], cwd=ROOT,
            env=environment(tmp_path), timeout=10, capture_output=True,
        )
        assert result.returncode == 2 and variable.encode() in result.stderr
        monkeypatch.setenv(variable, "test-only-debugger")
        with external_server(tmp_path, announced):
            assert httpx.get(announced["Server"], trust_env=False, timeout=3).status_code == 401
    assert all("blocked" not in journal.read_text() for journal in tmp_path.glob("*.net"))
