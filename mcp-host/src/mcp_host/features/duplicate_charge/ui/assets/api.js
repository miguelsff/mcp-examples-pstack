export class ApiError extends Error {
  constructor(status, code) {
    super("La solicitud no pudo completarse.");
    this.status = status;
    this.code = code;
  }
}

export async function request(path, { method = "GET", body, csrf, signal, keepalive = false } = {}) {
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
  if (!response.ok) {
    const detail = await response.json().catch(() => null);
    throw new ApiError(response.status, detail?.code);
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
