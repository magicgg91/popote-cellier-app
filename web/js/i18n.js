// Traductions : les textes de l'interface vivent dans /i18n/<langue>.json.
// Un élément porte data-i18n="clé" ; son texte est remplacé par textContent.

let messages = {};

export async function loadMessages(lang = "fr") {
  const response = await fetch(`/i18n/${lang}.json`);
  messages = response.ok ? await response.json() : {};
  return messages;
}

export function t(key, params = {}) {
  const text = messages[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? `{${name}}`));
}

export function translatePage(root = document) {
  for (const element of root.querySelectorAll("[data-i18n]")) {
    element.textContent = t(element.dataset.i18n);
  }
}
