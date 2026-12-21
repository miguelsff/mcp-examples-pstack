export function renderExamples(container, phrases, send) {
  container.replaceChildren(...phrases.map((text) => {
    const button = document.createElement("button");
    button.className = "suggestion";
    button.type = "button";
    button.textContent = text;
    button.addEventListener("click", () => send(text));
    return button;
  }));
}
