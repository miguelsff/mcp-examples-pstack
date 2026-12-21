import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, publicChatError, publicReply, request } from "../../src/mcp_host/features/duplicate_charge/ui/assets/api.js";

test("acepta el mensaje original y la constancia del contrato público", () => {
  const message = { conversation_id: "conversation", message: "Tu constancia es EXT-0001." };
  const reply = {
    ...message,
    result: { claim_id: "REC-0001", reversal_id: "EXT-0001", amount: "899.00", currency: "PEN" },
  };
  assert.equal(publicReply(reply, "conversation"), reply);
  assert.equal(publicReply({ ...message, proposal_id: "proposal" }).proposal_id, "proposal");
  assert.equal(publicReply({ ...message, result: { claim_id: "REC-0001" } }).message, message.message);
});

test("rechaza campos privados, constancias incompletas y respuestas de otro chat", () => {
  const reply = { conversation_id: "conversation", message: "Tu reclamo está registrado." };
  assert.throws(() => publicReply({ ...reply, verdict: "confirmed" }), TypeError);
  assert.throws(() => publicReply({
    ...reply,
    result: { claim_id: "REC-0001", verification_id: "private" },
  }), TypeError);
  assert.throws(() => publicReply({
    ...reply,
    result: { claim_id: "REC-0001", reversal_id: "EXT-0001" },
  }), TypeError);
  assert.throws(() => publicReply({ ...reply, message: "  " }), TypeError);
  assert.throws(() => publicReply(reply, "different"), TypeError);
});

test("limita las solicitudes al mismo origen con CSRF en memoria y sin caché", async (t) => {
  const fetchMock = t.mock.method(globalThis, "fetch", async () => Response.json({ status: "proposed" }));
  const { signal } = new AbortController();
  await request("advisor/cases/conversation", { signal });
  await request("chat/consent", { method: "POST", body: { accepted: true }, csrf: "csrf", signal });

  const [first, second] = fetchMock.mock.calls.map(({ arguments: args }) => args);
  assert.equal(first[0], "/api/advisor/cases/conversation");
  assert.deepEqual(first[1].headers, { Accept: "application/json" });
  assert.equal(second[0], "/api/chat/consent");
  assert.deepEqual(second[1].headers, {
    Accept: "application/json",
    "Content-Type": "application/json",
    "X-CSRF-Token": "csrf",
  });
  assert.deepEqual(JSON.parse(second[1].body), { accepted: true });
  for (const [, options] of [first, second]) {
    assert.equal(options.credentials, "same-origin");
    assert.equal(options.mode, "same-origin");
    assert.equal(options.cache, "no-store");
    assert.equal(options.redirect, "error");
    assert.equal(options.signal, signal);
  }
});

test("distingue un conflicto de una revocación sin cuerpo", async (t) => {
  t.mock.method(globalThis, "fetch", async (_url, { method }) => method === "DELETE"
    ? new Response(null, { status: 204 })
    : Response.json({ code: "claim_not_reversible" }, { status: 409 }));
  await assert.rejects(request("advisor/claims/REC-0001/confirm", { method: "POST", csrf: "csrf" }),
    (error) => error instanceof ApiError && error.status === 409 && error.code === "claim_not_reversible");
  assert.equal(await request("session", { method: "DELETE", csrf: "csrf", keepalive: true }), undefined);
});

test("el chat informa de la indisponibilidad sin exponer detalles técnicos", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json({ code: "upstream_unavailable" }, { status: 503 }));
  const body = { text: "Me cobraron dos veces" };
  const path = "chat/messages";
  await assert.rejects(request(path, { method: "POST", body }), error =>
    error.status === 503 && publicChatError(error, path, body) ===
      "El servicio no está disponible. Vuelve a enviar tu mensaje más tarde.");
});

test("un 503 al aceptar un reclamo no aconseja reenviar el consentimiento", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json({ code: "outcome_unknown" }, { status: 503 }));
  const body = { accepted: true };
  const path = "chat/consent";
  await assert.rejects(request(path, { method: "POST", body }), error =>
    error.status === 503 && error.message === "La solicitud no pudo completarse."
    && publicChatError(error, path, body) === "No pudimos confirmar si el banco registró tu reclamo.");
});
