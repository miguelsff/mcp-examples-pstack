import { ApiError, request, nonempty, publicReply } from "./api.js";
import { resetChat, addMessage, setTyping } from "./chat.js";
import { renderAdvisor, canConfirm } from "./advisor.js";
import { tracePanel } from "./traces.js";
import { renderExamples } from "./scenarios.js";

const byId = (id) => document.getElementById(id);
const login = byId("login");
const loginForm = byId("login-form");
const username = byId("username");
const password = byId("password");
const showPassword = byId("show-password");
const signIn = byId("sign-in");
const retryLogout = byId("retry-logout");
const loginError = byId("login-error");
const workspace = byId("workspace");
const sessionLabel = byId("session-label");
const chatForm = byId("chat-form");
const message = byId("message");
const send = byId("send");
const examples = byId("examples");
const consent = byId("consent");
const accept = byId("accept");
const decline = byId("decline");
const chatError = byId("chat-error");
const advisor = byId("advisor");
const advisorError = byId("advisor-error");
const refresh = byId("refresh");
const traces = tracePanel(byId("traces"));

const sessionDuration = 15 * 60 * 1000;
const sessionPath = "session";
const sessionEnded = "Tu sesión terminó. Vuelve a iniciar sesión.";
const readError = "No pudimos actualizar el panel. Intenta actualizarlo de nuevo.";

let session;
let loginRequest;
let logoutRequest;
let pendingLogout;

function updateLogin() {
  signIn.disabled = Boolean(loginRequest || pendingLogout);
  username.disabled = password.disabled = showPassword.disabled = Boolean(pendingLogout);
  retryLogout.hidden = !pendingLogout || Boolean(logoutRequest);
}

async function revokeSession() {
  if (!pendingLogout || logoutRequest) return;
  logoutRequest = request(sessionPath, {
    method: "DELETE", csrf: pendingLogout, keepalive: true,
  });
  updateLogin();
  try {
    await logoutRequest;
    pendingLogout = undefined;
  } catch (error) {
    if (error.status === 401) {
      pendingLogout = undefined;
    } else {
      loginError.textContent = "No se pudo verificar el cierre de sesión. Vuelve a intentarlo.";
    }
  } finally {
    logoutRequest = undefined;
    updateLogin();
    if (!login.hidden && !pendingLogout) username.focus();
  }
}

function setPasswordVisible(visible) {
  password.type = visible ? "text" : "password";
  showPassword.setAttribute("aria-pressed", String(visible));
  showPassword.setAttribute("aria-label", visible ? "Ocultar contraseña" : "Mostrar contraseña");
}

function paint(current) {
  const busy = Boolean(current?.busy);
  const proposal = Boolean(current?.proposalId);
  examples.hidden = !current || current.started || !examples.childElementCount;
  for (const button of examples.children) button.disabled = busy;
  consent.hidden = !proposal;
  accept.disabled = decline.disabled = !proposal || busy;
  message.disabled = send.disabled = !current || busy || proposal;
  refresh.disabled = !current?.conversationId || busy;

  let panel = current?.panel ?? null;
  if (panel && current.confirmationUncertain) {
    panel = { ...panel, outcome_unknown: true, can_confirm: false };
  } else if (panel && current.panelUnreadable) {
    panel = { ...panel, can_confirm: false };
  }
  renderAdvisor(panel, busy);
}

function closeSession({ reason = "", revoke = false, focus = true } = {}) {
  const current = session;
  session = undefined;
  loginRequest?.abort();
  loginRequest = undefined;
  if (current) {
    clearTimeout(current.expiration);
    current.controller.abort();
    if (revoke) pendingLogout = current.csrf;
    current.csrf = current.panel = current.conversationId = current.proposalId = undefined;
    current.lastMessage = current.lastReceipt = undefined;
  }
  username.value = password.value = message.value = sessionLabel.textContent = "";
  setPasswordVisible(false);
  loginError.textContent = reason;
  traces.reset();
  chatError.textContent = advisorError.textContent = "";
  setTyping(false);
  resetChat();
  examples.replaceChildren();
  paint();
  workspace.hidden = true;
  login.hidden = false;
  updateLogin();
  if (pendingLogout) revokeSession();
  else if (focus) username.focus();
}

function active(current) {
  if (!current || session !== current) return false;
  if (Date.now() < current.deadline) return true;
  closeSession({ reason: sessionEnded, revoke: true });
  return false;
}

function authFailure(current, error) {
  if (!active(current)) return true;
  if (error.status === 401 || (error.status === 403 && error.code !== "consent_required" && !error.toolDenied)) {
    closeSession({ reason: sessionEnded });
    return true;
  }
  return false;
}

function call(current, path, options = {}) {
  return request(path, {
    ...options,
    csrf: options.method === "POST" ? current.csrf : undefined,
    signal: current.controller.signal,
    onTrace: trace => { if (active(current) && !current.advisor) traces.add(trace); },
  });
}

function showPublic(current, reply, repeat = false) {
  current.conversationId = reply.conversation_id;
  current.proposalId = reply.proposal_id;
  const receipt = reply.result?.reversal_id;
  if (receipt ? receipt !== current.lastReceipt : repeat || reply.message !== current.lastMessage) {
    addMessage("agent", reply.message);
    current.lastMessage = reply.message;
    if (receipt) current.lastReceipt = receipt;
  }
}

function showPanel(current, panel) {
  if (!panel || panel.conversation_id !== current.conversationId || !nonempty(panel.status)) {
    throw new TypeError("Respuesta del panel inválida.");
  }
  const reply = publicReply(panel.public, current.conversationId);
  current.panel = panel;
  current.panelUnreadable = false;
  if (panel.status === "reversed" || panel.confirmation === "stale") {
    current.confirmationUncertain = false;
  }
  showPublic(current, reply);
}

async function readPanel(current) {
  if (!current.advisor) return;
  advisorError.textContent = "";
  try {
    const panel = await call(current, `advisor/cases/${encodeURIComponent(current.conversationId)}`);
    if (active(current)) showPanel(current, panel);
  } catch (error) {
    if (authFailure(current, error)) return;
    current.panelUnreadable = true;
    advisorError.textContent = readError;
  }
}

async function run(current, operation) {
  current.busy = true;
  paint(current);
  try {
    await operation();
  } finally {
    if (active(current)) {
      current.busy = false;
      setTyping(false);
      paint(current);
    }
  }
}

function consentError(error, accepted) {
  if (error.code === "proposal_stale" || error.code === "consent_required") {
    return "Esta propuesta ya no está vigente.";
  }
  if (!accepted) return "No pudimos confirmar la cancelación de la propuesta.";
  if (error.code === "forbidden" || error.code === "dependency_unavailable") {
    return "No pudimos validar la autorización para registrar tu reclamo.";
  }
  return "No pudimos confirmar si el banco registró tu reclamo.";
}

async function writeChat(current, path, body, customerText, usedProposal) {
  addMessage("customer", customerText);
  chatError.textContent = "";
  setTyping(true);
  try {
    const reply = publicReply(await call(current, path, { method: "POST", body }), current.conversationId);
    if (!active(current)) return;
    setTyping(false);
    showPublic(current, reply, true);
    if (reply.examples) {
      current.started = false;
      renderExamples(examples, reply.examples, sendMessage);
    }
    await readPanel(current);
  } catch (error) {
    if (authFailure(current, error)) return;
    setTyping(false);
    if (usedProposal && !current.advisor) {
      chatError.textContent = consentError(error, body.accepted);
    } else if (usedProposal) {
      const conflict = error.status === 409;
      await readPanel(current);
      if (!active(current)) return;
      if (conflict && !current.panelUnreadable && current.panel?.status === "expired") {
        chatError.textContent = "La propuesta venció. Solicita otra revisión de los cargos.";
      } else if (current.proposalId) {
        chatError.textContent = "La respuesta no llegó. Elige de nuevo si deseas registrar el reclamo.";
      } else if (!current.panel?.claim_id) {
        chatError.textContent = "No pudimos verificar la respuesta. Actualiza el panel para consultar el estado.";
      }
    } else if (error instanceof ApiError && error.status === 503) {
      chatError.textContent = error.message;
    } else {
      chatError.textContent = "No pudimos revisar tu mensaje. Intenta enviarlo de nuevo.";
    }
  }
}

function sendMessage(value) {
  const current = session;
  const text = value.trim();
  if (!active(current) || current.busy || current.proposalId || !text || text.length > 500) return;
  current.started = true;
  message.value = "";
  const body = { text };
  if (current.conversationId) body.conversation_id = current.conversationId;
  return run(current, () => writeChat(current, "chat/messages", body, text));
}

async function choose(accepted) {
  const current = session;
  if (!active(current) || current.busy || !current.proposalId) return;
  const body = {
    conversation_id: current.conversationId, proposal_id: current.proposalId, accepted,
  };
  const text = accepted ? "Sí, acepto registrar el reclamo." : "No, prefiero cancelar.";
  current.proposalId = undefined;
  await run(current, () => writeChat(current, "chat/consent", body, text, true));
  if (!active(current)) return;
  if (current.proposalId) {
    accept.focus();
    return;
  }
  if (accepted && current.advisor && matchMedia("(max-width: 800px)").matches) {
    advisor.focus({ preventScroll: true });
    advisor.scrollIntoView({ block: "start" });
  } else if (document.activeElement === document.body) {
    message.focus({ preventScroll: true });
  }
}

function mayConfirm(current) {
  return !current.confirmationUncertain && !current.panelUnreadable && canConfirm(current.panel);
}

function decide(action) {
  const current = session;
  if (!active(current) || current.busy || !mayConfirm(current)) return;
  const path = `advisor/claims/${encodeURIComponent(current.panel.claim_id)}/${action}`;
  return run(current, async () => {
    advisorError.textContent = "";
    try {
      const panel = await call(current, path, { method: "POST" });
      if (!active(current)) return;
      if (action === "confirm" && (panel?.status !== "reversed" || !panel.reversal_id
          || panel.reversal_id !== panel.public?.result?.reversal_id)) {
        throw new TypeError("Constancia inválida.");
      }
      showPanel(current, panel);
    } catch (error) {
      if (authFailure(current, error)) return;
      if (error.code === "dependency_unavailable") {
        current.panelUnreadable = true;
        advisorError.textContent = "No pudimos verificar el permiso. Actualiza el panel para revisar el reclamo.";
        return;
      }
      if (action === "confirm") current.confirmationUncertain = true;
      await readPanel(current);
      if (!active(current) || current.panelUnreadable || current.panel?.status === "reversed") return;
      if (current.confirmationUncertain) {
        advisorError.textContent = "El resultado del extorno sigue sin verificarse. Puedes actualizar el panel.";
      } else if (action === "confirm" || !current.panel?.deferred) {
        advisorError.textContent = "No pudimos completar la operación. Revisa el estado del reclamo.";
      }
    }
  });
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (loginRequest || pendingLogout || session) return;
  const body = { username: username.value.trim(), password: password.value };
  password.value = "";
  setPasswordVisible(false);
  loginError.textContent = "";
  if (!body.username || !body.password.trim()) {
    loginError.textContent = "Ingresa el usuario y la contraseña.";
    return;
  }
  const controller = new AbortController();
  loginRequest = controller;
  updateLogin();
  const deadline = Date.now() + sessionDuration;
  try {
    const reply = await request(sessionPath, { method: "POST", body, signal: controller.signal });
    if (loginRequest !== controller) return;
    const isAdvisor = nonempty(reply?.advisor_id) && nonempty(reply?.attention_id);
    if (!nonempty(reply?.csrf_token) || (!isAdvisor && !nonempty(reply?.customer_id))) {
      throw new TypeError("Respuesta de ingreso inválida.");
    }
    session = { controller, deadline, csrf: reply.csrf_token, advisor: isAdvisor };
    advisor.hidden = document.querySelector(".jump").hidden = !isAdvisor;
    if (!active(session)) return;
    session.expiration = setTimeout(() => closeSession({ reason: sessionEnded, revoke: true }), deadline - Date.now());
    username.value = "";
    sessionLabel.textContent = isAdvisor ? `${reply.advisor_id} · Atención ${reply.attention_id}` : reply.customer_id;
    resetChat();
    login.hidden = true;
    workspace.hidden = false;
    paint(session);
    const focusTarget = matchMedia("(max-width: 800px)").matches ? byId("conversation") : message;
    focusTarget.focus({ preventScroll: true });
    const current = session;
    try {
      const data = await call(current, "chat/examples");
      if (!active(current) || current.started) return;
      renderExamples(examples, data.messages, sendMessage);
      paint(current);
    } catch (error) {
      if (!authFailure(current, error) && !current.started) {
        chatError.textContent = "No pudimos cargar los ejemplos de conversación.";
      }
    }
  } catch (error) {
    if (loginRequest !== controller) return;
    loginError.textContent = error.status === 401
      ? "El usuario o la contraseña son incorrectos."
      : "No pudimos iniciar sesión. Intenta de nuevo.";
  } finally {
    if (loginRequest === controller) {
      loginRequest = undefined;
      updateLogin();
    }
  }
});

retryLogout.addEventListener("click", () => {
  loginError.textContent = "";
  revokeSession();
});
showPassword.addEventListener("click", () => setPasswordVisible(password.type === "password"));
byId("logout").addEventListener("click", () => closeSession({ revoke: true }));
chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage(message.value);
});
message.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  chatForm.requestSubmit();
});
accept.addEventListener("click", () => choose(true));
decline.addEventListener("click", () => choose(false));
refresh.addEventListener("click", () => {
  const current = session;
  if (active(current) && current.conversationId && !current.busy) {
    run(current, async () => {
      await readPanel(current);
      if (active(current) && !current.panelUnreadable && canConfirm(current.panel)) {
        current.confirmationUncertain = false;
      }
    });
  }
});
byId("confirm").addEventListener("click", () => decide("confirm"));
byId("defer").addEventListener("click", () => decide("defer"));
window.addEventListener("pagehide", () => closeSession({ revoke: true, focus: false }));
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) active(session);
});

closeSession({ focus: false });
