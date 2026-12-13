// Construction du DOM sans innerHTML : h("button", { class: "btn", onClick }, "Texte").

const SVG_NS = "http://www.w3.org/2000/svg";
// Liens jamais acceptés dans un href, même venus d'une archive restaurée.
const UNSAFE_LINK = /^\s*(javascript|vbscript|data):/i;

// Adresse web sûre pour un lien vers l'extérieur (http ou https), sinon null.
export function safeHref(url) {
  return typeof url === "string" && /^https?:\/\/[^\s]+$/i.test(url) ? url : null;
}

export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props ?? {})) {
    if (value == null || value === false) continue;
    if (key === "class") element.className = value;
    else if (key === "text") element.textContent = value;
    else if (key.startsWith("on") && typeof value === "function") element.addEventListener(key.slice(2).toLowerCase(), value);
    else if ((key === "href" || key === "action") && UNSAFE_LINK.test(String(value))) continue;
    else element.setAttribute(key, value === true ? "" : String(value));
  }
  append(element, children);
  return element;
}

export function append(element, children) {
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false) continue;
    element.append(child instanceof Node ? child : String(child));
  }
  return element;
}

export function icon(name, extraClass = "") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", `icon ${extraClass}`.trim());
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

export function replaceChildren(element, ...children) {
  element.replaceChildren();
  return append(element, children);
}
