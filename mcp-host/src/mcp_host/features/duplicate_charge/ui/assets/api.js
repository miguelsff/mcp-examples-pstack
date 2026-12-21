export class ApiError extends Error {
  constructor(status, code, trace) {
    super("La solicitud no pudo completarse.");
    this.status = status;
    this.code = code;
    const last = trace?.steps.at(-1);
    this.toolDenied = code === "forbidden"
      && (["Gateway", "Server"].includes(last?.[0]) || last?.[1] === "catalog")
      && last[3] === "denied";
  }
}

export function publicChatError(error, path, body) {
  if (path === "chat/messages") {
    return error.status === 503
      ? "El servicio no está disponible. Vuelve a enviar tu mensaje más tarde."
      : "No pudimos revisar tu mensaje. Intenta enviarlo de nuevo.";
  }
  if (error.code === "proposal_stale" || error.code === "consent_required") {
    return "Esta propuesta ya no está vigente.";
  }
  if (!body.accepted) return "No pudimos confirmar la cancelación de la propuesta.";
  if (error.code === "forbidden" || error.code === "dependency_unavailable") {
    return "No pudimos validar la autorización para registrar tu reclamo.";
  }
  return "No pudimos confirmar si el banco registró tu reclamo.";
}

function readTrace(headers) {
  const id = headers.get("X-Request-Id");
  if (!id || !/^[a-f0-9]{32}$/.test(id)) return;
  try {
    const steps = JSON.parse(headers.get("X-Trace-Steps"));
    if (Array.isArray(steps) && steps.length && steps.every(step =>
      Array.isArray(step) && step.length === 4 && typeof step[0] === "string"
      && typeof step[1] === "string" && Number.isFinite(step[2]) && step[2] >= 0
      && ["ok", "denied", "error", "hidden"].includes(step[3]))) return { id, steps };
  } catch {
    // El diagnóstico es opcional y no cambia el resultado del chat.
  }
}

export async function request(path, { method = "GET", body, csrf, signal, keepalive = false, onTrace } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (csrf) headers["X-CSRF-Token"] = csrf;

  const response = await fetch(`/api/${path}`, {
    method,
    headers,
    body: JSON.stringify(body),
    signal,
    keepalive,
    credentials: "same-origin",
    mode: "same-origin",
    cache: "no-store",
    redirect: "error",
  });
  const trace = onTrace && !signal?.aborted ? readTrace(response.headers) : undefined;
  if (trace) onTrace(trace);
  if (!response.ok) {
    const detail = await response.json().catch(() => null);
    throw new ApiError(response.status, detail?.code, trace);
  }
  if (response.status !== 204) return response.json();
}

export const nonempty = (value) => typeof value === "string" && value.trim().length > 0;
export const claimId = (value) => typeof value === "string" && /^REC-\d+$/.test(value);
const receiptId = (value) => typeof value === "string" && /^EXT-\d+$/.test(value);
const credit = (value) => typeof value === "string"
  && /^(?:[1-9]\d*\.\d{2}|0\.(?:0[1-9]|[1-9]\d))$/.test(value);
const currency = (value) => typeof value === "string" && /^[A-Z]{3}$/.test(value);
const publicKeys = ["conversation_id", "message", "proposal_id", "result", "examples"];
const resultKeys = ["claim_id", "reversal_id", "amount", "currency"];

function hasOnly(value, keys) {
  return value && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).every((key) => keys.includes(key));
}

export function publicReply(value, conversationId) {
  if (!hasOnly(value, publicKeys) || !nonempty(value.conversation_id) || !nonempty(value.message)
      || ("examples" in value && (!Array.isArray(value.examples) || !value.examples.every(nonempty)))
      || (conversationId && value.conversation_id !== conversationId)
      || (value.proposal_id != null && !nonempty(value.proposal_id))) {
    throw new TypeError("Respuesta pública inválida.");
  }
  const result = value.result;
  if (result == null) return value;
  const validReceipt = result.reversal_id == null
    ? result.amount == null && result.currency == null
    : receiptId(result.reversal_id) && credit(result.amount) && currency(result.currency);
  if (!hasOnly(result, resultKeys) || !claimId(result.claim_id) || !validReceipt) {
    throw new TypeError("Resultado público inválido.");
  }
  return value;
}
