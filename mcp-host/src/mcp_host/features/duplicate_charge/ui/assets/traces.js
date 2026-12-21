const results = { ok: "Correcto", denied: "Denegado", error: "Error", hidden: "Oculto" };
const actions = {
  messages: "Mensaje", consent: "Consentimiento", authorize: "Autorización",
  ownership: "Titularidad", execute: "Ejecución", introspect: "Validar sesión",
  exchange: "Canje", context: "Contexto", read: "Consulta", verify: "Verificación",
  list: "Visibilidad", call: "Permiso de llamada", consents: "Registrar consentimiento",
  scenarios: "Escenarios", summary: "Resumen", catalog: "Catálogo de la sesión", validate: "Validación",
  proposal: "Propuesta de lectura",
  body_limit: "Límite de tamaño de la petición",
  proposal_stale: "Propuesta vencida o no vigente", forward: "Reenvío al servidor",
};

function label(operation) {
  const [action, tool] = operation.split(" ");
  return [actions[action] ?? action, tool].filter(Boolean).join(" · ");
}

function element(tag, text) {
  const item = document.createElement(tag);
  item.textContent = text;
  return item;
}

function row([component, operation, duration, result]) {
  const item = element("li", "");
  item.dataset.result = result;
  item.append(element("strong", component), element("span", results[result]),
    element("small", label(operation)), element("small", `${duration} ms`));
  return item;
}

export function tracePanel(panel) {
  const select = panel.querySelector("select");
  const id = panel.querySelector("code");
  const status = panel.querySelector("[role=status]");
  const list = panel.querySelector("ol");
  const history = new Map();
  let count = 0;

  function show() {
    const steps = history.get(select.value);
    const [component, operation, , result] = steps.at(-1);
    id.textContent = select.value;
    status.dataset.result = result;
    status.textContent = `Último paso: ${component} · ${label(operation)} · ${results[result]}`;
    list.replaceChildren(...steps.map(row));
    list.scrollTop = result === "ok" ? 0 : list.scrollHeight;
  }

  select.addEventListener("change", show);
  return {
    add({ id, steps }) {
      if (!history.size) select.replaceChildren();
      history.set(id, steps);
      const [, operation, duration, result] = steps[0];
      const title = `#${++count} · ${label(operation)} · ${results[result]} · ${duration} ms`;
      select.prepend(new Option(title, id));
      if (history.size > 30) {
        history.delete(select.lastElementChild.value);
        select.lastElementChild.remove();
      }
      select.disabled = false;
      select.value = id;
      show();
    },
    reset() {
      count = 0;
      history.clear();
      select.disabled = true;
      select.replaceChildren(new Option("Aún no hay peticiones"));
      id.textContent = status.textContent = "";
      list.replaceChildren();
    },
  };
}
