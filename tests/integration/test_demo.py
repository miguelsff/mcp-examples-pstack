"""Recorrido sin red externa desde la entrada Python hasta el chat del Host."""
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
COMMAND = ["./mcp-server/.venv/Scripts/python.exe", "-m", "dev", "demo"]
MESSAGES = "/api/chat/messages"


@contextmanager
def demo(tmp_path, *options, close=b"\n"):
    env = os.environ | {
        "PYTHONPATH": str(Path(__file__).with_name("offline")),
        "DEMO_TEST_AUDIT": str(tmp_path),
        "PYTHONUTF8": "1",
    }
    output = tmp_path / "console.txt"
    with output.open("wb") as stream, subprocess.Popen(
        [*COMMAND, *options], cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=stream, stderr=subprocess.STDOUT,
    ) as launcher:
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                log = output.read_text(encoding="utf-8")
                if launcher.poll() is not None:
                    pytest.fail(f"La demo terminó con código {launcher.returncode}")
                if "Demo lista" in log:
                    break
                time.sleep(.1)
            else:
                pytest.fail("La demo no anunció el chat")
            announced = dict(line.split(": ", 1) for line in log.splitlines() if ": " in line)
            accounts = Path(announced["Cuentas"])
            origin = announced["Chat"].rstrip("/")
            credentials = json.loads(accounts.read_text(encoding="utf-8"))
            yield origin, credentials
        finally:
            if launcher.poll() is None:
                launcher.communicate(close, timeout=15)
    assert launcher.returncode == 0
    assert not accounts.parent.exists()
    assert not any(password in output.read_text(encoding="utf-8") for password in credentials.values())
    verify_destinations(tmp_path, announced)
    for name in ("Chat", "Gateway", "Server", "CAS"):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", httpx.URL(announced[name]).port))


def verify_destinations(tmp_path, announced):
    journals = list(tmp_path.glob("*.net"))
    assert len(journals) == 5
    destinations = set()
    requests = set()
    for journal in journals:
        events = journal.read_text().splitlines()
        assert "ready" in events and "blocked" not in events
        for pair in [event for event in events if event.startswith("pair ")]:
            events.remove(pair.replace("pair ", "socket ", 1))
        for event in events:
            if event != "ready" and not event.startswith("pair "):
                transport, address = event.split()
                assert address.startswith("127.0.0.1:")
                destinations.add(address)
                if transport == "tcp":
                    requests.add(address)
    expected = {httpx.URL(announced[service]).netloc.decode() for service in ("Chat", "CAS", "Gateway", "Server")}
    assert destinations == expected
    assert requests == expected - {httpx.URL(announced["Chat"]).netloc.decode()}


@contextmanager
def chat(service, username):
    origin, accounts = service
    with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=20, trust_env=False) as browser:
        browser.get("/").raise_for_status()
        response = browser.post("/api/session", json={"username": username, "password": accounts[username]})
        browser.headers["X-CSRF-Token"] = response.raise_for_status().json()["csrf_token"]
        yield browser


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
            result = subprocess.run(COMMAND, cwd=ROOT, input=b"\n", capture_output=True, timeout=60)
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
