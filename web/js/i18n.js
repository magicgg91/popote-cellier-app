// Traductions : les textes de l'interface vivent dans /i18n/<langue>.json.
// Dans le HTML : data-i18n (texte) et data-i18n-aria-label (nom accessible).
// Dans le JavaScript : la fonction t, avec des paramètres entre accolades.

// Langues livrées ; la première sert quand rien d'autre ne convient.
export const LANGUAGES = ["fr", "en"];
const LANGUAGE_KEY = "popote.language";

let messages = {};
let locale = "fr-FR";
let language = null;

// Réglage du compte (« auto », « fr », « en ») → langue à afficher. En « auto » :
// la première langue du navigateur que Popote connaît.
export function resolveLanguage(setting = "auto") {
  if (LANGUAGES.includes(setting)) return setting;
  for (const tag of navigator.languages ?? [navigator.language]) {
    const base = String(tag).toLowerCase().split("-")[0];
    if (LANGUAGES.includes(base)) return base;
  }
  return LANGUAGES[0];
}

// Avant la connexion, l'appareil se souvient du dernier réglage choisi.
export function rememberedLanguage() {
  try {
    return localStorage.getItem(LANGUAGE_KEY) ?? "auto";
  } catch {
    return "auto";
  }
}

const FALLBACK = {
  "error.server": "Le serveur ne répond pas. Réessayez dans un instant. / The server is not responding.",
  "common.loading": "…",
};

export async function loadMessages(lang = "fr") {
  try {
    const response = await fetch(`/i18n/${lang}.json`);
    messages = response.ok ? await response.json() : {};
  } catch {
    // Textes injoignables (réseau coupé, cache vide) : l'application s'affiche quand même,
    // avec un message minimal plutôt qu'une page blanche. Seule exception admise aux textes en dur.
    messages = { ...FALLBACK };
  }
  locale = messages["meta.locale"] ?? locale;
  language = lang;
  document.documentElement.lang = lang;
  return messages;
}

// Applique le réglage du compte ; renvoie vrai si la langue affichée a changé.
export async function useLanguage(setting) {
  try {
    localStorage.setItem(LANGUAGE_KEY, setting);
  } catch {
    // Sans stockage : la page de connexion suivra le navigateur.
  }
  const lang = resolveLanguage(setting);
  if (lang === language) return false;
  await loadMessages(lang);
  translatePage();
  return true;
}

export function getLanguage() {
  return language ?? LANGUAGES[0];
}

export function t(key, params = {}) {
  const text = messages[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => String(params[name] ?? `{${name}}`));
}

// Forme du pluriel selon la langue : « one » ou « other » (1,5 kilo en français, 1.5 kilos en anglais).
const pluralRules = new Map();
export function pluralForm(count) {
  if (!pluralRules.has(locale)) pluralRules.set(locale, new Intl.PluralRules(locale));
  return pluralRules.get(locale).select(count) === "one" ? "one" : "other";
}

// Clé suivie de .one ou .other selon le nombre.
export function tn(key, count, params = {}) {
  return t(`${key}.${pluralForm(count)}`, params);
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
