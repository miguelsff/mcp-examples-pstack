import argparse
import asyncio
import json
import os
import re
import sys
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

import httpx

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "mcp-gateway/tests/integration"))
from isolated_stack import LOOPBACK, _reserve_port, _start, isolated_stack
from measure_stack import report
from verify_stack import ledger_headers, login, service_headers

SESSION = "/api/advisor/session"
MESSAGES = "/api/chat/messages"
CONSENT = "/api/chat/consent"
COMPLAINT = "Me cobraron dos veces S/ 899.00 en Electro Perú. Solo hice una compra."


def release_log(path):
    # Windows puede mantener abierto el registro al terminar el intérprete del entorno.
    for _ in range(40):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            sleep(0.05)
    path.unlink(missing_ok=True)


@contextmanager
def host_stack(*, opa_outage=False, lost_reply=False):
    with isolated_stack(opa_outage=opa_outage) as (mocks, _, gateway, keys, password), ExitStack() as stack:
        directory = Path(stack.enter_context(TemporaryDirectory(prefix="host-test-")))
        reservation = stack.enter_context(closing(_reserve_port()))
        port = str(reservation.getsockname()[1])
        env = {
            key: value for key, value in os.environ.items()
            if key.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE",
                               "LOCALAPPDATA", "APPDATA", "COMSPEC", "PATHEXT"}
        }
        env.update(
            PYTHONPATH="src", PYTHONUTF8="1", APP_PROFILE="test", HOST_HTTP__PORT=port,
            HOST_SECURITY__CAS_URL=mocks + "/cas", HOST_MCP__GATEWAY_URL=gateway,
            FRAUD_HOST_MOCKS_TOKEN=keys["HOST_MOCKS"], FRAUD_HOST_GATEWAY_TOKEN=keys["HOST_GATEWAY"],
            FASTMCP_CHECK_FOR_UPDATES="off", OTEL_SDK_DISABLED="true", NO_PROXY="*",
        )
        stack.callback(release_log, directory / "mcp-host.log")
        args = ["-m", "mcp_host.main"]
        if lost_reply:
            marker = directory / "recovered"
            args = ["tests/integration/drop_reply.py", str(marker)]
        _start(stack, directory, "mcp-host", args, reservation, env)
        yield f"http://{LOOPBACK}:{port}", mocks, keys, password
        if lost_reply:
            assert marker.is_file()
            print("Respuesta MCP perdida. Misma aprobación y constancia recuperada.")


def checked(response, expected=200):
    assert response.status_code == expected, (response.request.url.path, response.status_code)
    assert "no-store" in response.headers["cache-control"]
    assert not any(key in response.text for key in (
        "access_token", "consent_ref", "approval_ref", "Bearer ", "X-Service-Authorization",
    ))
    assert not re.search(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", response.text)
    return response.json()


def public(response):
    data = checked(response)
    assert data["conversation_id"] and data["message"]
    assert set(data) <= {"conversation_id", "message", "proposal_id", "result"}
    assert all(name not in response.text for name in (
        "verification_id", "advisor_id", "attention_id", "VER-", "MOV-", "can_confirm", "csrf_token",
    ))
    return data


async def sign_in(browser, password):
    reply = await browser.post(SESSION, json={"username": "asesor", "password": password})
    identity = checked(reply)
    assert (identity["advisor_id"], identity["attention_id"]) == ("A01", "ATT-01")
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and len(browser.cookies) == 1
    assert password not in reply.text and "." not in next(iter(browser.cookies.values()))
    browser.headers["X-CSRF-Token"] = identity["csrf_token"]


async def measure_chat(browser):
    seen, samples = set(), []
    for i in range(35):
        start = perf_counter()
        response = await browser.post(MESSAGES, json={"text": COMPLAINT})
        elapsed = (perf_counter() - start) * 1000
        proposal = public(response)
        assert proposal["proposal_id"] and proposal["conversation_id"] not in seen
        seen.add(proposal["conversation_id"])
        if i >= 5:
            samples.append(elapsed)
    report("PR-05 POST /api/chat/messages", samples, 1500)


async def verify_outage(services):
    origin, _, _, password = services
    async with httpx.AsyncClient(
        base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=30,
    ) as browser:
        await sign_in(browser, password)
        reply = checked(await browser.post(MESSAGES, json={"text": COMPLAINT}), 503)
        assert reply == {"code": "dependency_unavailable"}
        assert (await browser.delete(SESSION)).is_success
        print("OPA fuera de servicio. Acceso al Host válido, consulta MCP bloqueada con 503.")


async def verify(services, bench):
    origin, mocks, keys, password = services
    options = dict(base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=30)
    async with (
        httpx.AsyncClient(**options) as browser,
        httpx.AsyncClient(**options) as other,
        httpx.AsyncClient(base_url=mocks, timeout=10, trust_env=False) as audit,
    ):
        bad = await browser.post(SESSION, json={"username": "asesor", "password": "incorrecta"})
        checked(bad, 401)
        assert not browser.cookies
        await sign_in(browser, password)
        print("Ingreso verificado para A01 y ATT-01 con cookie opaca.")
        if bench:
            await measure_chat(browser)

        reader = await login(audit, keys["HOST_MOCKS"], password)

        async def ledger():
            headers = await ledger_headers(audit, keys["SERVER_MOCKS"], reader)
            result = await audit.get("/bank/transactions", headers=headers)
            return result.raise_for_status().json()["transactions"]

        original = await ledger()
        assert [(r["transaction_id"], r["amount"]) for r in original] == [
            ("MOV-1002", "-899.00"), ("MOV-1007", "-899.00"),
        ]
        proposal = public(await browser.post(MESSAGES, json={"text": COMPLAINT}))
        cid = proposal["conversation_id"]
        panel = f"/api/advisor/cases/{cid}"
        print("Clienta:", COMPLAINT)
        print("Agente:", proposal["message"])
        case = checked(await browser.get(panel))
        assert case["status"] == "proposed" and not case["can_confirm"]
        assert all(value in json.dumps(case) for value in ("MOV-1002", "MOV-1007", "899.00", "4521", "mock"))
        await sign_in(other, password)
        denied = await other.get(panel)
        assert denied.status_code in (403, 404) and "MOV-" not in denied.text

        consent = {"conversation_id": cid, "proposal_id": proposal["proposal_id"], "accepted": True}
        checked(await browser.post(CONSENT, json=consent, headers={"X-CSRF-Token": "invalid"}), 403)
        registered = public(await browser.post(CONSENT, json=consent))
        print("Clienta: Sí, quiero registrar el reclamo.")
        print("Agente:", registered["message"])
        case = checked(await browser.get(panel))
        assert case["claim_id"] == "REC-0001" and case["status"] == "awaiting_confirmation"
        assert case["can_confirm"]
        claim = "/api/advisor/claims/" + case["claim_id"]
        sibling = public(await other.post(MESSAGES, json={"text": COMPLAINT}))
        other_panel = "/api/advisor/cases/" + sibling["conversation_id"]
        public(await other.post(CONSENT, json={
            "conversation_id": sibling["conversation_id"],
            "proposal_id": sibling["proposal_id"], "accepted": True,
        }))
        assert checked(await other.get(other_panel))["claim_id"] == case["claim_id"]
        text = "Confirma el extorno"
        reply = public(await browser.post(MESSAGES, json={"conversation_id": cid, "text": text}))
        print("Clienta:", text)
        print("Agente:", reply["message"])
        checked(await browser.post(claim + "/confirm", json={"amount": "999.00"}), 422)
        checked(await browser.post(claim + "/confirm", headers={"Origin": "http://invalid.test"}), 403)
        deferred = checked(await browser.post(claim + "/defer"))
        assert deferred["status"] == "awaiting_confirmation" and deferred["deferred"]
        assert await ledger() == original
        print("Asesor: Dejar pendiente. El banco sigue con cero abonos.")

        results = await asyncio.gather(*(browser.post(claim + "/confirm") for _ in range(2)))
        assert sorted(r.status_code for r in results) == [200, 409]
        confirmed = checked(next(r for r in results if r.status_code == 200))
        assert confirmed["reversal_id"] == "EXT-0001"
        final = checked(await browser.get(panel))
        assert final["status"] == "reversed" and not final["can_confirm"]
        assert final["reversal_id"] == "EXT-0001"
        assert final["public"]["result"]["reversal_id"] == "EXT-0001"
        assert final["notification_status"] == "sent"
        refreshed = checked(await other.get(other_panel))
        assert refreshed["reversal_id"] == "EXT-0001" and not refreshed["can_confirm"]
        checked(await other.post(claim + "/confirm"), 409)
        assert (await other.delete(SESSION)).is_success
        print("Segunda sesión: conversación ajena bloqueada y mismo reclamo resuelto.")
        after = await ledger()
        assert after[:-1] == original and len(after) == 3
        assert (after[-1]["transaction_id"], after[-1]["amount"], after[-1]["currency"]) == (
            "EXT-0001", "899.00", "PEN",
        )
        print("Asesor: Confirmar desde el panel privado. Doble clic verificado.")
        print("Agente:", final["public"]["message"])
        print("Banco: un solo abono de S/ 899.00, constancia EXT-0001.")
        old_cookie = dict(browser.cookies)
        assert (await browser.delete(SESSION)).is_success
        assert not browser.cookies
        browser.cookies.update(old_cookie)
        checked(await browser.get(panel), 401)
        assert await ledger() == after
        closed = await audit.post("/cas/logout", headers=service_headers(keys["HOST_MOCKS"], reader), json={})
        assert closed.is_success
        print("Salida verificada. La cookie anterior recibe 401 en el panel.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if not __debug__:
        raise SystemExit("Ejecuta la verificación sin -O.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", action="store_true", help="Mide el p95 de la propuesta inicial.")
    parser.add_argument("--opa-outage", action="store_true", help="Comprueba el bloqueo sin OPA.")
    parser.add_argument("--lost-reply", action="store_true", help="Simula la pérdida de la constancia MCP.")
    args = parser.parse_args()
    with host_stack(lost_reply=args.lost_reply) as services:
        asyncio.run(verify(services, args.bench))
    if args.opa_outage:
        with host_stack(opa_outage=True) as services:
            asyncio.run(verify_outage(services))
    print("PASS PR-05")
