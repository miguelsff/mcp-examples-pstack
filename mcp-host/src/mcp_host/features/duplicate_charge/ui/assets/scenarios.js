export function renderExamples(container, phrases, onSelect) {
  container.replaceChildren(...phrases.map((text) => {
    const button = document.createElement("button");
    button.className = "suggestion";
    button.type = "button";
    button.textContent = text;
    button.addEventListener("click", () => onSelect(text));
    return button;
  }));
}
