"""Añade solo las diferencias del flujo del asesor a los contratos de clientes."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTRACTS = HERE.parents[1] / "contracts/fraud"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def catalog():
    tools = read(CONTRACTS / "tools.v1.json")["tools"]
    extra = read(HERE / "tools.json")
    claim, = [tool for tool in tools if tool["name"] == "create_claim"]
    claim["outputSchema"]["properties"]["status"] = extra["claim_status"]
    return tools + extra["tools"]


def calls():
    cases = read(CONTRACTS / "examples.v1.json")["calls"]
    for name, samples in read(HERE / "examples.json")["calls"].items():
        cases.setdefault(name, []).extend(samples)
    return cases


def http():
    data = read(CONTRACTS / "http.v1.json")
    extra = read(HERE / "http.json")
    for key in ("services", "web", "errors"):
        data[key].extend(extra[key])
    for route in data["services"]:
        if route["path"] in ("/cas/exchange", "/opa/decision"):
            route["optional"].append("claim_id")
    data["mcp"]["permissions"].update(extra["mcp"]["permissions"])
    data["mcp"]["confirmation"] = extra["mcp"]["confirmation"]
    return data
