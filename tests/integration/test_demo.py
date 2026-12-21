"""Recorrido sin red externa desde la entrada Python hasta el chat del Host."""
import socket
import subprocess
import sys
from contextlib import contextmanager

import pytest

from dev import stack
from local_stack import COMMAND, MESSAGES, ROOT, chat, launcher, verify_destinations


@contextmanager
def demo(tmp_path, *options, close=b"\n"):
    with launcher(tmp_path, "demo", *options, close=close) as (service, announced):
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


def test_confirming_customer_receives_a_claim_number_offline(tmp_path):
    with demo(tmp_path, "--dynamic-ports") as service:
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
    with demo(tmp_path, "--dynamic-ports") as service:
        read_summary(service)


def test_openai_key_reaches_only_the_two_model_processes(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-launcher")
    with launcher(tmp_path, "demo", "--dynamic-ports", "--openai") as (service, _):
        with chat(service, "cliente-a") as browser:
            assert browser.get("/api/chat/examples").raise_for_status().json() == {"messages": []}
    recipients = (tmp_path / "key-recipients.txt").read_text().splitlines()
    assert sorted(recipients) == ["mcp-host", "mcp-server"]
    assert "test-only-launcher" not in (tmp_path / "console.txt").read_text(encoding="utf-8")
    assert all("blocked" not in journal.read_text() for journal in tmp_path.glob("*.net"))


def test_demo_reads_only_the_selected_key_and_reloads_it_on_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(stack, "ROOT", tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    path = tmp_path / ".env"
    for target in ("server", "host"):
        path.write_text(f"OPENAI_API_KEY=only-{target}\nOTHER_SECRET=private\n", encoding="utf-8")
        envs = stack.configure(tmp_path, stack.PORTS, openai=target)
        assert envs[f"mcp-{target}"]["OPENAI_API_KEY"] == f"only-{target}"
        assert all("OPENAI_API_KEY" not in env for name, env in envs.items() if name != f"mcp-{target}")
        assert all("OTHER_SECRET" not in env for env in envs.values())
    monkeypatch.setenv("OPENAI_API_KEY", "from-environment")
    assert stack.configure(tmp_path, stack.PORTS, openai="host")["mcp-host"]["OPENAI_API_KEY"] == "from-environment"
    assert all("OPENAI_API_KEY" not in env for env in stack.configure(tmp_path, stack.PORTS).values())


@pytest.mark.parametrize("key", ["", "   ", "sk-...masked", "not a key"])
def test_openai_demo_rejects_incomplete_keys_before_starting_children(tmp_path, monkeypatch, key):
    monkeypatch.setenv("OPENAI_API_KEY", key)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY") as error:
        stack.configure(tmp_path, stack.PORTS, openai="both")
    if key.strip():
        assert key not in str(error.value)


def test_gateway_cannot_be_selected_as_an_openai_consumer(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    with pytest.raises(ValueError, match="--openai"):
        stack.configure(tmp_path, stack.PORTS, openai="gateway")


def test_busy_port_is_not_mistaken_for_our_service():
    with socket.socket() as other:
        for attempt in range(2):
            try:
                other.bind(("127.0.0.1", 8300))
            except OSError:
                reserved = False
            else:
                other.listen()
                reserved = True
            # Si otro dueño libera el puerto mientras arranca Python, Intro
            # cierra esa demo y repetimos manteniendo nosotros la reserva.
            result = subprocess.run([*COMMAND, "demo"], cwd=ROOT, input=b"\n", capture_output=True, timeout=60)
            if not reserved and result.returncode == 0 and attempt == 0:
                continue
            assert result.returncode != 0
            assert b"8300" in result.stderr and b"--dynamic-ports" in result.stderr
            if reserved:
                with socket.create_connection(other.getsockname(), timeout=1):
                    other.accept()[0].close()
            return


def test_shutdown_spares_an_unrelated_process_and_allows_another_demo(tmp_path):
    with subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE) as other:
        try:
            for index in range(2):
                run = tmp_path / str(index)
                run.mkdir()
                with demo(run, "--dynamic-ports", close=b"x\n") as service:
                    register_claim(service)
                    read_summary(service)
                assert other.poll() is None
        finally:
            other.communicate(b"\n", timeout=10)
