"""Recorrido sin red externa desde demo.sh hasta el chat del Host."""
import socket
import subprocess
import sys
from contextlib import contextmanager
from shutil import copyfile

import pytest

from dev import demo_config
from local_stack import (
    MESSAGES, PYTHON, ROOT, chat, demo_command, demo_environment, launcher, select_model, set_local_port,
    verify_destinations,
)


@pytest.mark.parametrize("mode", [[], ["dev"]], ids=["demo", "ide"])
@pytest.mark.parametrize("profile", ["prod", "test"])
def test_local_script_rejects_other_profiles_before_preparing_services(tmp_path, mode, profile):
    env = demo_environment(tmp_path) | {
        "APP_PROFILE": profile,
        "FRAUD_PRIVATE_KEY_FILE": str(tmp_path / "missing.pem"),
    }
    result = subprocess.run(
        [*demo_command(), *mode], cwd=ROOT, env=env, input=b"", capture_output=True, timeout=15,
    )
    assert result.returncode == 2, result.stderr.decode(errors="replace")
    assert b"APP_PROFILE=local" in result.stderr
    assert not list(tmp_path.glob("*.net"))


@pytest.mark.parametrize("missing_key", ["FRAUD_PRIVATE_KEY_FILE", "FRAUD_PUBLIC_KEY_FILE"])
@pytest.mark.parametrize("mode", [[], ["dev"]], ids=["demo", "ide"])
def test_both_modes_require_existing_pems(tmp_path, missing_key, mode):
    missing = tmp_path / "missing.pem"
    env = demo_environment(tmp_path) | {missing_key: str(missing)}
    result = subprocess.run(
        [*demo_command(), *mode], cwd=ROOT, env=env, input=b"", capture_output=True, timeout=15,
    )
    assert result.returncode != 0
    assert missing_key.encode() in result.stderr, result.stderr.decode(errors="replace")
    assert not missing.exists()
    assert not (tmp_path / "pem-consumers.txt").exists()


@contextmanager
def demo(tmp_path, *, close=b"\n", keys=None):
    with launcher(tmp_path, "demo", close=close, keys=keys) as (service, announced):
        yield service
    verify_destinations(tmp_path, announced)


def register_claim(service):
    with chat(service, "cliente-a") as browser:
        proposal = browser.post(MESSAGES, json={"text": "Me cobraron dos veces"}).raise_for_status().json()
        reply = browser.post("/api/chat/consent", json={
            "conversation_id": proposal["conversation_id"],
            "proposal_id": proposal["proposal_id"],
            "accepted": True,
        }).raise_for_status().json()
        assert reply["result"] == {"claim_id": "REC-0001"}
        assert "REC-0001" in reply["message"] and "en revisión" in reply["message"]


def test_confirming_customer_receives_a_claim_number_at_the_yaml_port_offline(tmp_path, monkeypatch):
    config = select_model(tmp_path, monkeypatch, "host", "mock")
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
    set_local_port(config, port)
    monkeypatch.setenv("HOST_HTTP__PORT", "8000")
    with demo(tmp_path) as service:
        assert service == f"http://127.0.0.1:{port}"
        register_claim(service)


def read_summary(service):
    with chat(service, "cliente-b") as browser:
        first = browser.post(MESSAGES, json={"text": "Tengo un cobro duplicado"}).raise_for_status().json()
        reply = browser.post(MESSAGES, json={
            "conversation_id": first["conversation_id"], "text": "S/ 35",
        }).raise_for_status().json()
        assert "compras distintas" in reply["message"]
        assert "proposal_id" not in reply and "result" not in reply


def test_read_only_customer_finishes_with_a_summary_offline(tmp_path):
    with demo(tmp_path) as service:
        read_summary(service)


def test_server_key_alone_keeps_the_default_demo_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("SERVER_OPENAI_API_KEY", "test-only-summary")
    monkeypatch.setenv("SERVER_LLM__PROVIDER", "openai")
    monkeypatch.setenv("SERVER_SECURITY__ALLOWED_HOSTS", '["api.openai.com"]')
    monkeypatch.delenv("SERVER_CONFIG_DIR", raising=False)
    with demo(tmp_path) as service:
        read_summary(service)
    assert not (tmp_path / "key-recipients.txt").exists()
    assert "pueden generar cargos" not in (tmp_path / "console.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("host,server,recipients", [
    ("mock", "openai", ["mcp-server OPENAI_API_KEY"]),
    ("openai", "openai", ["mcp-host OPENAI_API_KEY", "mcp-server OPENAI_API_KEY"]),
    ("openai", "foundry", ["mcp-host OPENAI_API_KEY", "mcp-server SERVER_FOUNDRY_ACCESS_TOKEN"]),
    ("foundry", "mock", ["mcp-host HOST_FOUNDRY_ACCESS_TOKEN"]),
])
def test_demo_delivers_only_the_credentials_requested_by_yaml(tmp_path, monkeypatch, host, server, recipients):
    monkeypatch.setenv("HOST_LLM__PROVIDER", "openai")
    monkeypatch.setenv("HOST_SECURITY__ALLOWED_HOSTS", '["api.openai.com"]')
    for target, provider in (("host", host), ("server", server)):
        select_model(tmp_path, monkeypatch, target, provider)
        monkeypatch.setenv(f"{target.upper()}_OPENAI_API_KEY", f"test-only-key-{target}")
        monkeypatch.setenv(f"{target.upper()}_FOUNDRY_ACCESS_TOKEN", f"test-only-token-{target}")

    with launcher(tmp_path, "demo") as (service, _):
        with chat(service, "cliente-a") as browser:
            messages = browser.get("/api/chat/examples").raise_for_status().json()["messages"]
            assert bool(messages) == (host == "mock")
    assert sorted((tmp_path / "key-recipients.txt").read_text().splitlines()) == recipients
    output = (tmp_path / "console.txt").read_text(encoding="utf-8")
    assert "test-only-" not in output
    assert output.count("pueden generar cargos") == len(recipients)
    assert all("blocked" not in journal.read_text() for journal in tmp_path.glob("*.net"))


def test_demo_rereads_provider_and_credential_after_restart(tmp_path, monkeypatch):
    select_model(tmp_path, monkeypatch, "server", "openai")
    keys = str(demo_config.FIXTURES / "cas-private.pem"), str(demo_config.FIXTURES / "cas-public.pem")
    for key in ("test-first", "test-renewed"):
        monkeypatch.setenv("SERVER_OPENAI_API_KEY", key)
        envs = demo_config.configure(keys=keys)
        assert envs["mcp-server"]["OPENAI_API_KEY"] == key
    select_model(tmp_path, monkeypatch, "server", "mock")
    assert "OPENAI_API_KEY" not in demo_config.configure(keys=keys)["mcp-server"]


def test_launcher_has_no_provider_option():
    help_text = subprocess.check_output([*demo_command(), "--help"], cwd=ROOT)
    assert b"--openai" not in help_text
    assert b"--dynamic-ports" not in help_text
    assert b"application-local.yaml" in help_text
    result = subprocess.run([*demo_command(), "--openai"], cwd=ROOT, input=b"\n", capture_output=True, timeout=10)
    assert result.returncode == 2


@pytest.mark.parametrize("mode", [[], ["dev"]], ids=["demo", "ide"])
def test_launcher_rejects_dynamic_ports_before_preparing_services(tmp_path, mode):
    env = demo_environment(tmp_path) | {"FRAUD_PRIVATE_KEY_FILE": str(tmp_path / "missing.pem")}
    result = subprocess.run(
        [*demo_command(), *mode, "--dynamic-ports"], cwd=ROOT, env=env,
        input=b"", capture_output=True, timeout=15,
    )
    assert result.returncode == 2, result.stderr.decode(errors="replace")
    assert b"--dynamic-ports" not in result.stderr
    assert not list(tmp_path.glob("*.net"))


def test_python_mode_no_longer_starts_the_environment():
    result = subprocess.run([PYTHON, "-m", "dev", "dev"], cwd=ROOT, capture_output=True, timeout=10)
    assert result.returncode != 0
    assert b"dev.__main__" in result.stderr


@pytest.mark.parametrize("mode", [[], ["dev"]], ids=["demo", "ide"])
def test_busy_yaml_port_is_reported_without_starting_services(tmp_path, monkeypatch, mode):
    config = select_model(tmp_path, monkeypatch, "server", "mock")
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        set_local_port(config, port)
        monkeypatch.setenv("SERVER_HTTP__PORT", "8200")
        result = subprocess.run(
            [*demo_command(), *mode], cwd=ROOT, env=demo_environment(tmp_path),
            input=b"", capture_output=True, timeout=15,
        )
        assert result.returncode == 1, result.stderr.decode(errors="replace")
        assert f"mcp-server: puerto {port} no disponible".encode() in result.stderr
        assert [entry.read_text().splitlines() for entry in tmp_path.glob("*.net")] == [["ready"]]
        assert not (tmp_path / "pem-consumers.txt").exists()
        with socket.create_connection(other.getsockname(), timeout=1):
            other.accept()[0].close()


def test_shutdown_spares_an_unrelated_process_and_allows_another_demo(tmp_path):
    private = copyfile(demo_config.FIXTURES / "cas-private.pem", tmp_path / "preexisting-private.pem")
    public = copyfile(demo_config.FIXTURES / "cas-public.pem", tmp_path / "preexisting-public.pem")
    keys = private, public
    timestamps = [key.stat().st_mtime_ns for key in keys]
    with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as other:
        try:
            for index in range(2):
                run = tmp_path / str(index)
                run.mkdir()
                with demo(run, close=b"x\n", keys=keys) as service:
                    register_claim(service)
                    read_summary(service)
                assert other.poll() is None
                assert sorted((run / "pem-consumers.txt").read_text().splitlines()) == [
                    "mcp-gateway FRAUD_PUBLIC_KEY_FILE preexisting-public.pem",
                    "mcp-server FRAUD_PUBLIC_KEY_FILE preexisting-public.pem",
                    "mocks FRAUD_PRIVATE_KEY_FILE preexisting-private.pem",
                ]
                assert [key.stat().st_mtime_ns for key in keys] == timestamps
        finally:
            other.communicate(b"\n", timeout=10)
