"""Arranque desde una copia de la plantilla adaptada, con el Gateway y el CAS locales."""
import shutil
import subprocess
import sys

import pytest
import yaml
from fastapi.responses import JSONResponse

from customer_stack import ROOT, chat_session, customer_services, serve
from isolated_stack import _stop
from mcp_host.shared.errors import Failure
from mcp_server.server import create_app
from server_process import server_environment, wait_for_startup

SERVER = ROOT / "mcp-server"
ALL = {"get_transactions", "detect_duplicates", "verify_payment", "summarize_case", "create_claim"}


def adapt(root, active, *exclude):
    package = root / "mcp_server"
    retired = ALL - active
    shutil.copytree(SERVER / "src/mcp_server", package,
                    ignore=shutil.ignore_patterns("__pycache__", *retired, *exclude))
    registry = package / "registry.py"
    source = registry.read_text(encoding="utf-8")
    for name in retired:
        source = source.replace(f"from .features.{name}.tool import {name}\n", "")
        source = source.replace(f"    {name},\n", "")
    registry.write_text(source, encoding="utf-8")


async def startup(tmp_path, monkeypatch, unused=()):
    async with customer_services(tmp_path, monkeypatch) as (_, sock):
        env = server_environment(SERVER / "config", sock.getsockname()[1])
        for key in unused:
            env["SERVER_" + key] = "invalid-unused"
        return subprocess.run(
            [sys.executable, "-c", "from mcp_server.server import create_app; create_app()"],
            cwd=tmp_path, env=env, capture_output=True, timeout=30,
        )


def without_summary(root):
    adapt(root, ALL - {"summarize_case"}, "llm")
    for name in ("application.yaml", "application-local.yaml"):
        data = yaml.safe_load((SERVER / "config" / name).read_text(encoding="utf-8"))
        del data["llm"]
        (root / name).write_text(yaml.safe_dump(data), encoding="utf-8")


@pytest.mark.asyncio
async def test_authorized_query_without_summary_or_model(tmp_path, monkeypatch):
    without_summary(tmp_path)
    async with customer_services(tmp_path, monkeypatch) as (services, sock):
        port = sock.getsockname()[1]
        sock.close()
        env = server_environment(tmp_path, port)
        del env["SERVER_LLM__MOCK_URL"]
        with subprocess.Popen([sys.executable, "-m", "mcp_server.server"], cwd=tmp_path, env=env) as proc:
            try:
                await wait_for_startup(proc, port)
                actor = await services.login("cliente-a")
                async with services.host.connect(actor) as tools:
                    assert all(tools.allows(name) for name in (
                        "get_transactions", "detect_duplicates", "verify_payment", "create_claim",
                    ))
                    assert not tools.allows("summarize_case")
                    result = await tools.call("get_transactions", {})
                    assert [tx["transaction_id"] for tx in result["transactions"]] == ["MOV-1002", "MOV-1007"]
            finally:
                _stop(proc)


@pytest.mark.asyncio
@pytest.mark.parametrize("content, reason", [
    (None, b"missing"),
    (b"  \n", b"empty"),
    (b"private-text\xff", b"UTF-8"),
])
async def test_active_summary_requires_a_readable_prompt(tmp_path, monkeypatch, content, reason):
    adapt(tmp_path, ALL, "prompt.md")
    prompt = tmp_path / "mcp_server/features/summarize_case/prompt.md"
    if content is not None:
        prompt.write_bytes(content)
    proc = await startup(tmp_path, monkeypatch)
    error = proc.stderr.splitlines()[-1] if proc.stderr else b""
    assert proc.returncode != 0
    assert b"summarize_case" in error and b"prompt.md" in error and reason in error
    assert b"private-text" not in proc.stderr and b"FileNotFoundError" not in proc.stderr


@pytest.mark.asyncio
@pytest.mark.parametrize("active, excluded, unused", [
    ("get_transactions", ["llm", "payment_client.py"],
     ["LLM__PROVIDER", "CLIENTS__PAYMENT_URL", "FRAUD__DUPLICATE_WINDOW_SECONDS"]),
    ("create_claim", ["llm", "payment_client.py"],
     ["LLM__PROVIDER", "CLIENTS__PAYMENT_URL", "FRAUD__DUPLICATE_WINDOW_SECONDS"]),
    ("detect_duplicates", ["llm", "clients"], ["LLM__PROVIDER", "CLIENTS__BANK_URL", "CLIENTS__PAYMENT_URL"]),
    ("verify_payment", ["llm", "bank_client.py"],
     ["LLM__PROVIDER", "CLIENTS__BANK_URL", "FRAUD__DUPLICATE_WINDOW_SECONDS"]),
    ("summarize_case", [], ["FRAUD__DUPLICATE_WINDOW_SECONDS"]),
])
async def test_each_operation_can_start_alone(tmp_path, monkeypatch, active, excluded, unused):
    adapt(tmp_path, {active}, *excluded)
    proc = await startup(tmp_path, monkeypatch, unused)
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")


@pytest.mark.asyncio
async def test_restore_summary_then_lose_the_provider_during_a_call(tmp_path, monkeypatch):
    async with customer_services(tmp_path, monkeypatch) as (services, sock):
        monkeypatch.setenv("SERVER_CONFIG_DIR", str(tmp_path))
        base = SERVER / "config/application.yaml"
        shutil.copyfile(base, tmp_path / base.name)
        profile = SERVER / "config/application-test.yaml"
        data = yaml.safe_load(profile.read_text(encoding="utf-8"))
        del data["llm"]["provider"]
        (tmp_path / profile.name).write_text(yaml.safe_dump(data), encoding="utf-8")
        with pytest.raises(ValueError, match="summarize_case.*llm.provider.*required"):
            create_app()

        async with chat_session(services, monkeypatch) as chat, chat() as client:
            assert (await client.get("/api/chat/examples")).status_code == 200
        assert services.foundry_requests and not services.summary_requests

        shutil.copyfile(profile, tmp_path / profile.name)
        async with serve(create_app(), sock):
            actor = await services.login("cliente-a")
            async with services.host.connect(actor) as tools:
                assert all(tools.allows(name) for name in ALL)
                arguments = {"pair": {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}}
                assert (await tools.call("summarize_case", arguments))["source"] == "mock"
                services.overrides["/foundry/summary"] = JSONResponse({}, status_code=503)
                with pytest.raises(Failure, match="upstream_unavailable"):
                    await tools.call("summarize_case", arguments)
                assert len(services.summary_requests) == 2
                assert (await tools.call("get_transactions", {}))["transactions"]


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter, operation", [
    ("bank_client.py", b"get_transactions"),
    ("payment_client.py", b"verify_payment"),
    ("mock_client.py", b"summarize_case"),
    ("chat_completions.py", None),
])
async def test_only_selected_adapters_must_be_installed(tmp_path, monkeypatch, adapter, operation):
    adapt(tmp_path, ALL, adapter)
    proc = await startup(tmp_path, monkeypatch)
    if operation is None:
        assert proc.returncode == 0
    else:
        assert proc.returncode != 0
        assert operation in proc.stderr and b"not installed" in proc.stderr
        assert b"ModuleNotFoundError" not in proc.stderr


@pytest.mark.asyncio
async def test_unknown_resource_in_a_tool_declaration_blocks_startup(tmp_path, monkeypatch):
    adapt(tmp_path, ALL)
    tool = tmp_path / "mcp_server/features/get_transactions/tool.py"
    source = tool.read_text(encoding="utf-8").replace('requires=("bank",)', 'requires=("unknown",)')
    tool.write_text(source, encoding="utf-8")
    proc = await startup(tmp_path, monkeypatch)
    assert proc.returncode != 0
    assert b"get_transactions: unknown resource" in proc.stderr
