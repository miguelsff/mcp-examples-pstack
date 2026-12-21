import { request, nonempty, publicChatError, publicReply } from "./api.js";
import { resetChat, addMessage, setTyping } from "./chat.js";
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
const traces = tracePanel(byId("traces"));

const sessionDuration = 15 * 60 * 1000;
const sessionPath = "session";
const draftSuggestion = "Me cobraron dos veces";
const sessionEnded = "Tu sesión terminó. Vuelve a iniciar sesión.";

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
    current.csrf = current.conversationId = current.proposalId = undefined;
  }
  username.value = password.value = message.value = sessionLabel.textContent = "";
  setPasswordVisible(false);
  loginError.textContent = reason;
  traces.reset();
  chatError.textContent = "";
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
    onTrace: trace => { if (active(current)) traces.add(trace); },
  });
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

async function writeChat(current, path, body, customerText) {
  addMessage("customer", customerText);
  chatError.textContent = "";
  setTyping(true);
  try {
    const reply = publicReply(await call(current, path, { method: "POST", body }), current.conversationId);
    if (!active(current)) return;
    setTyping(false);
    current.conversationId = reply.conversation_id;
    current.proposalId = reply.proposal_id;
    addMessage("agent", reply.message);
    if (reply.examples) {
      current.started = false;
      renderExamples(examples, reply.examples, selectExample);
    }
  } catch (error) {
    if (authFailure(current, error)) return;
    setTyping(false);
    chatError.textContent = publicChatError(error, path, body);
  }
}

function selectExample(text) {
  if (text !== draftSuggestion) {
    sendMessage(text);
    return;
  }
  const current = session;
  if (!active(current) || message.disabled) return;
  current.suggestionDraft = true;
  message.value = text;
  message.focus({ preventScroll: true });
}

function sendMessage(value) {
  const current = session;
  const text = value.trim();
  if (!active(current) || current.busy || current.proposalId || !text || text.length > 500) return;
  current.started = true;
  current.suggestionDraft = false;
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
  await run(current, () => writeChat(current, "chat/consent", body, text));
  if (!active(current)) return;
  if (current.proposalId) {
    accept.focus();
    return;
  }
  if (document.activeElement === document.body) {
    message.focus({ preventScroll: true });
  }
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
    if (!nonempty(reply?.csrf_token) || !nonempty(reply?.customer_id)) {
      throw new TypeError("Respuesta de ingreso inválida.");
    }
    session = { controller, deadline, csrf: reply.csrf_token };
    if (!active(session)) return;
    session.expiration = setTimeout(() => closeSession({ reason: sessionEnded, revoke: true }), deadline - Date.now());
    username.value = "";
    sessionLabel.textContent = reply.customer_id;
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
      renderExamples(examples, data.messages, selectExample);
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
message.addEventListener("input", () => {
  if (session?.suggestionDraft && !message.value) session.suggestionDraft = false;
});
message.addEventListener("keydown", (event) => {
  if (session?.suggestionDraft) return;
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  chatForm.requestSubmit();
});
accept.addEventListener("click", () => choose(true));
decline.addEventListener("click", () => choose(false));
window.addEventListener("pagehide", () => closeSession({ revoke: true, focus: false }));
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) active(session);
});

closeSession({ focus: false });
