// Coquille de l'application : profil, apparence, navigation entre les vues.
import { ApiError, getProfile, logout, saveModule, saveSettings } from "./api.js";
import { h, icon, replaceChildren } from "./dom.js";
import { loadMessages, t, translatePage } from "./i18n.js";
import { homeView } from "./views/home.js";
import { recipesView } from "./views/recipes.js";
import { settingsView } from "./views/settings.js";
import { signedOutView } from "./views/signed-out.js";
import { welcomeView } from "./views/welcome.js";

const ROUTES = {
  "": { view: homeView, nav: "home" },
  recettes: { view: recipesView, nav: "recipes", module: "recipes" },
  reglages: { view: settingsView, nav: "settings" },
  bienvenue: { view: welcomeView, bare: true },
  deconnecte: { view: signedOutView, bare: true, public: true },
};
const NAV = [
  { id: "home", href: "#/", icon: "home" },
  { id: "recipes", href: "#/recettes", icon: "book", module: "recipes" },
  { id: "settings", href: "#/reglages", icon: "sliders" },
];
const APPEARANCE_KEY = "popote.appearance";

const viewElement = document.getElementById("view");
const navElement = document.getElementById("nav");
const state = { profile: null };

// --- Apparence : appliquée tout de suite, mémorisée sur l'appareil pour éviter un flash au chargement.
function applyAppearance({ theme, accent }) {
  document.documentElement.dataset.theme = theme;
  document.documentElement.dataset.accent = accent;
  try {
    localStorage.setItem(APPEARANCE_KEY, JSON.stringify({ theme, accent }));
  } catch {
    // Stockage indisponible (navigation privée) : sans conséquence.
  }
}

function restoreAppearance() {
  try {
    const saved = JSON.parse(localStorage.getItem(APPEARANCE_KEY) ?? "null");
    if (saved) applyAppearance(saved);
  } catch {
    // Valeur illisible : on garde l'apparence par défaut.
  }
}

// --- Messages éphémères.
let toastTimer;
function toast(message) {
  document.querySelector(".toast")?.remove();
  const element = h("div", { class: "toast", role: "status" }, message);
  document.body.append(element);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => element.remove(), 4000);
}

// --- Actions partagées par les vues.
function moduleEnabled(id) {
  return state.profile?.modules.find((m) => m.id === id)?.enabled ?? false;
}

async function changeSettings(changes, { goHome = false } = {}) {
  const previous = state.profile.settings;
  state.profile.settings = { ...previous, ...changes };
  applyAppearance(state.profile.settings);
  render();
  try {
    state.profile = await saveSettings(changes);
    if (goHome) location.hash = "#/";
  } catch (error) {
    state.profile.settings = previous;
    applyAppearance(previous);
    toast(t("error.save"));
  }
  render();
}

async function changeModule(id, enabled) {
  try {
    state.profile = await saveModule(id, enabled);
  } catch {
    toast(t("error.save"));
  }
  render();
}

async function signOut() {
  try {
    await logout();
  } finally {
    state.profile = null;
    location.hash = "#/deconnecte";
  }
}

// --- Rendu.
function currentRoute() {
  const path = location.hash.replace(/^#\/?/, "").split("/")[0];
  return [path, ROUTES[path] ?? ROUTES[""]];
}

function renderNav(activeNav) {
  const items = NAV.filter((item) => !item.module || moduleEnabled(item.module));
  replaceChildren(
    navElement,
    items.map((item) =>
      h("a", { href: item.href, "aria-current": item.id === activeNav ? "page" : null }, icon(item.icon), t(`nav.${item.id}`)),
    ),
  );
}

function render() {
  const [path, route] = currentRoute();
  if (!route.public && !state.profile) return;
  if (state.profile && !state.profile.settings.onboarded && path !== "bienvenue") {
    location.replace("#/bienvenue");
    return;
  }
  if (route.module && !moduleEnabled(route.module)) {
    location.replace("#/");
    return;
  }
  const context = { profile: state.profile, state, changeSettings, changeModule, signOut, rerender: render, toast };
  // Garde le focus clavier sur le même contrôle après un nouveau rendu.
  const focusKey = document.activeElement?.getAttribute("data-focus-key");
  viewElement.classList.toggle("view--bare", Boolean(route.bare));
  replaceChildren(viewElement, route.view(context));
  if (focusKey) viewElement.querySelector(`[data-focus-key="${CSS.escape(focusKey)}"]`)?.focus();
  navElement.hidden = Boolean(route.bare);
  if (!route.bare) renderNav(route.nav);
  document.title = route.nav ? `${t(`nav.${route.nav}`)} · ${t("app.name")}` : t("app.name");
}

let lastPath = null;
window.addEventListener("hashchange", () => {
  const [path] = currentRoute();
  render();
  if (path !== lastPath) {
    viewElement.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
  lastPath = path;
});

async function start() {
  restoreAppearance();
  await loadMessages("fr");
  translatePage();
  const [, route] = currentRoute();
  if (route.public) {
    render();
    return;
  }
  try {
    state.profile = await getProfile();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      location.assign("/auth/login");
      return;
    }
    replaceChildren(viewElement, h("div", { class: "empty" }, h("p", {}, t("error.server"))));
    return;
  }
  applyAppearance(state.profile.settings);
  lastPath = currentRoute()[0];
  render();
}

start();
