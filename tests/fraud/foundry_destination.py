"""Segundo destino controlado con el protocolo de Chat Completions de Azure."""
import json
import socket
from shutil import copyfile

import pytest_asyncio
import yaml
from fastapi import FastAPI, Request

from customer_stack import ROOT, origin, serve

READS = {
    "START": "get_transactions",
    "TRANSACTIONS_LOADED": "detect_duplicates",
    "PAIR_SELECTED": "verify_payment",
    "PAYMENT_CHECKED": "summarize_case",
}


def configure(directory, component, endpoint, *, enabled=True, timeout=None):
    directory.mkdir(exist_ok=True)
    source = ROOT / f"mcp-{component}/config"
    copyfile(source / "application.yaml", directory / "application.yaml")
    profile = "application-local.yaml"
    data = yaml.safe_load((source / profile).read_text(encoding="utf-8"))
    if timeout is not None:
        data["llm"]["timeout_seconds"] = timeout
    if endpoint:
        data["llm"].update(provider="foundry" if enabled else "mock", foundry={
            "endpoint": endpoint, "deployment": f"{component}-deployment",
        })
    (directory / profile).write_text(yaml.safe_dump(data), encoding="utf-8")


@pytest_asyncio.fixture
async def destination():
    second = FastAPI()
    requests = []
    responses = []

    @second.post("/openai/v1/chat/completions")
    async def completion(request: Request):
        body = await request.json()
        requests.append(body)
        assert not request.url.query
        assert not {"authorization", "cookie", "x-service-authorization"} & set(request.headers)
        if responses:
            return responses.pop(0)
        if body["model"] == "host-deployment":
            state = json.loads(body["messages"][1]["content"])
            content = json.dumps({"action": READS[state["stage"]]})
        else:
            content = "Una sola compra generó dos cargos de {importe}."
        return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": content}}]}

    with socket.socket() as sock:
        endpoint = origin(sock)
        async with serve(second, sock):
            yield endpoint, requests, responses
