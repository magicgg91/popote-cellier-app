// Traductions : les textes de l'interface vivent dans /i18n/<langue>.json.
// Dans le HTML : data-i18n (texte) et data-i18n-aria-label (nom accessible).
// Dans le JavaScript : la fonction t, avec des paramètres entre accolades.

let messages = {};
let locale = "fr-FR";

export async function loadMessages(lang = "fr") {
  const response = await fetch(`/i18n/${lang}.json`);
  messages = response.ok ? await response.json() : {};
  locale = messages["meta.locale"] ?? locale;
  return messages;
}

export function t(key, params = {}) {
  const text = messages[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? `{${name}}`));
}

export function getLocale() {
  return locale;
}

export function translatePage(root = document) {
  for (const element of root.querySelectorAll("[data-i18n]")) {
    element.textContent = t(element.dataset.i18n);
  }
  for (const element of root.querySelectorAll("[data-i18n-aria-label]")) {
    element.setAttribute("aria-label", t(element.dataset.i18nAriaLabel));
  }
}
