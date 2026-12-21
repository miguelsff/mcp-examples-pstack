"""Recorrido sin red externa desde la entrada Python hasta el chat del Host."""
import json
import os
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / "mcp-server/.venv/Scripts/python.exe"
COMMAND = [PYTHON, "-m", "dev"]
MESSAGES = "/api/chat/messages"


def environment(tmp_path):
    return os.environ | {
        "PYTHONPATH": str(Path(__file__).with_name("offline")),
        "DEMO_TEST_AUDIT": str(tmp_path),
        "PYTHONUTF8": "1",
    }


@contextmanager
def launcher(tmp_path, mode, *options, close=b"\n"):
    env = environment(tmp_path)
    ready = "Demo lista" if mode == "demo" else "Entorno listo"
    output = tmp_path / "console.txt"
    with output.open("wb") as stream, subprocess.Popen(
        [*COMMAND, mode, *options], cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=stream, stderr=subprocess.STDOUT,
    ) as process:
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                log = output.read_text(encoding="utf-8")
                if process.poll() is not None:
                    pytest.fail(f"{mode} terminó con código {process.returncode}")
                if ready in log:
                    break
                time.sleep(.1)
            else:
                pytest.fail("La demo no anunció el chat")
            announced = dict(line.split(": ", 1) for line in log.splitlines() if ": " in line)
            accounts = Path(announced["Cuentas"])
            origin = announced["Chat"].rstrip("/")
            credentials = json.loads(accounts.read_text(encoding="utf-8"))
            yield (origin, credentials), announced
        finally:
            if process.poll() is None:
                process.communicate(close, timeout=15)
    assert process.returncode == 0
    assert not accounts.parent.exists()
    assert not any(password in output.read_text(encoding="utf-8") for password in credentials.values())
    for name in ("Chat", "Gateway", "Server", "CAS"):
        if name == "Server" and mode == "dev":
            continue
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", httpx.URL(announced[name]).port))


def verify_destinations(tmp_path, announced, processes=5):
    journals = list(tmp_path.glob("*.net"))
    assert len(journals) == processes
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
