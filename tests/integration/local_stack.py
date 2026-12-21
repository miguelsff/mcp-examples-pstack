"""Recorrido sin red externa desde demo.sh hasta el chat del Host."""
import os
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from shutil import copyfile

import httpx
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / "mcp-server/.venv/Scripts/python.exe"
MESSAGES = "/api/chat/messages"
DEMO_PASSWORDS = {"cliente-a": "demo-a", "cliente-b": "demo-b"}


def demo_command():
    git_core = Path(subprocess.check_output(["git", "--exec-path"], text=True).strip())
    return [git_core.parents[2] / "bin/bash.exe", "./demo.sh"]


def demo_environment(tmp_path, keys=None):
    env = environment(tmp_path)
    env["BASH_ENV"] = Path(__file__).with_name("offline").joinpath("demo-env.sh").as_posix()
    env.pop("APP_PROFILE", None)
    env.pop("FRAUD_PRIVATE_KEY_FILE", None)
    env.pop("FRAUD_PUBLIC_KEY_FILE", None)
    if keys is not None:
        private, public = keys
        env.update(FRAUD_PRIVATE_KEY_FILE=str(private), FRAUD_PUBLIC_KEY_FILE=str(public))
    return env


def select_model(tmp_path, monkeypatch, target, provider):
    source = ROOT / f"mcp-{target}/config"
    folder = tmp_path / target
    folder.mkdir(exist_ok=True)
    copyfile(source / "application.yaml", folder / "application.yaml")
    profile = "application-local.yaml"
    data = yaml.safe_load((source / profile).read_text(encoding="utf-8"))
    data["llm"]["provider"] = provider
    if provider == "openai":
        data["security"]["allowed_hosts"] = ["api.openai.com"]
    if provider == "foundry":
        data["security"]["allowed_hosts"] = ["model.example.test"]
        data["llm"]["foundry"] = {"endpoint": "https://model.example.test", "deployment": target}
    (folder / profile).write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setenv(f"{target.upper()}_CONFIG_DIR", str(folder))
    return folder


def set_local_port(folder, port):
    path = folder / "application-local.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["http"]["port"] = port
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


def environment(tmp_path):
    return os.environ | {
        "PYTHONPATH": str(Path(__file__).with_name("offline")),
        "DEMO_TEST_AUDIT": str(tmp_path),
        "PYTHONUTF8": "1",
    }


@contextmanager
def launcher(tmp_path, mode, *, close=b"\n", keys=None):
    command = demo_command()
    if mode == "dev":
        command.append("dev")
    env = demo_environment(tmp_path, keys)
    ready = "Demo lista" if mode == "demo" else "Entorno listo"
    output = tmp_path / "console.txt"
    with output.open("wb") as stream, subprocess.Popen(
        command, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=stream, stderr=subprocess.STDOUT,
    ) as process:
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                log = output.read_text(encoding="utf-8")
                if process.poll() is not None:
                    pytest.fail(f"{mode} terminó con código {process.returncode}\n{log}")
                if ready in log:
                    break
                time.sleep(.1)
            else:
                pytest.fail("La demo no anunció el chat")
            announced = dict(line.split(": ", 1) for line in log.splitlines() if ": " in line)
            assert "Cuentas" not in announced
            if mode == "dev":
                ide = Path(announced["IDE"])
                assert list(ide.parent.iterdir()) == [ide]
            yield announced["Chat"].rstrip("/"), announced
        finally:
            if process.poll() is None:
                process.communicate(close, timeout=15)
    assert process.returncode == 0
    if mode == "dev":
        assert not ide.parent.exists()
    console = output.read_text(encoding="utf-8")
    assert not any(password in console for password in DEMO_PASSWORDS.values())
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
    component_calls = expected - {httpx.URL(announced["Chat"]).netloc.decode()}
    assert destinations == component_calls
    assert requests == component_calls


@contextmanager
def chat(origin, username):
    with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=20, trust_env=False) as browser:
        browser.get("/").raise_for_status()
        response = browser.post("/api/session", json={"username": username, "password": DEMO_PASSWORDS[username]})
        browser.headers["X-CSRF-Token"] = response.raise_for_status().json()["csrf_token"]
        yield browser
