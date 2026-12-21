"""Recorrido sin red externa desde la entrada Python hasta el chat del Host."""
import socket
import subprocess
import sys
from contextlib import contextmanager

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
