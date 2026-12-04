// Coquille de l'application : profil, apparence, navigation entre les vues.
import { ApiError, getProfile, logout, saveModule, saveSettings } from "./api.js";
import { h, icon, replaceChildren } from "./dom.js";
import { loadMessages, t, translatePage } from "./i18n.js";
import * as timers from "./timers.js";
import { cookingView } from "./views/cooking.js";
import { homeEditView } from "./views/home-edit.js";
import { homeView } from "./views/home.js";
import { recipeEditView } from "./views/recipe-edit.js";
import { recipeView } from "./views/recipe.js";
import { recipesView } from "./views/recipes.js";
import { settingsView } from "./views/settings.js";
import { signedOutView } from "./views/signed-out.js";
import { welcomeView } from "./views/welcome.js";

// Chaque route : un motif sur le chemin après « #/ », la vue, l'onglet actif.
// layout « bare » : sans barre de navigation ; « flush » : sans marges en haut ;
// « full » : plein écran, sans navigation ni marges.
const ROUTES = [
  { path: /^$/, view: homeView, nav: "home" },
  { path: /^accueil\/modifier$/, view: homeEditView, layout: "bare", title: "home.edit" },
  { path: /^recettes$/, view: recipesView, nav: "recipes", module: "recipes" },
  { path: /^chercher$/, view: (context) => recipesView({ ...context, search: true }), nav: "search", module: "recipes" },
  { path: /^recettes\/nouvelle$/, view: (context) => recipeEditView({ ...context, mode: "new" }), module: "recipes", layout: "bare", title: "edit.title.new" },
  { path: /^recettes\/(\d+)$/, view: recipeView, module: "recipes", layout: "flush", title: "nav.recipes" },
  { path: /^recettes\/(\d+)\/cuisine$/, view: cookingView, module: "recipes", layout: "full", title: "cook.title" },
  { path: /^recettes\/(\d+)\/modifier$/, view: (context) => recipeEditView({ ...context, mode: "edit" }), module: "recipes", layout: "bare", title: "edit.title.edit" },
  { path: /^recettes\/(\d+)\/variante$/, view: (context) => recipeEditView({ ...context, mode: "variant" }), module: "recipes", layout: "bare", title: "edit.title.variant" },
  { path: /^reglages$/, view: settingsView, nav: "settings" },
  { path: /^bienvenue$/, view: welcomeView, layout: "bare" },
  { path: /^deconnecte$/, view: signedOutView, layout: "bare", public: true },
];
const NAV = [
  { id: "home", href: "#/", icon: "home" },
  { id: "recipes", href: "#/recettes", icon: "book", module: "recipes" },
  { id: "search", href: "#/chercher", icon: "search", module: "recipes" },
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
function toast(message, action, { duration } = {}) {
  document.querySelector(".toast")?.remove();
  const element = h(
    "div",
    { class: "toast", role: "status" },
    h("span", {}, message),
    action &&
      h("button", {
        type: "button",
        class: "toast__action",
        onClick: () => {
          element.remove();
          action.onClick();
        },
      }, action.label),
  );
  document.body.append(element);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => element.remove(), duration ?? (action ? 7000 : 4000));
}

// --- Minuteurs : l'alarme s'entend et s'affiche sur toutes les pages.
timers.setAlarmHandler((timer) => {
  toast(t("timer.done", { label: timer.label }), { label: t("timer.stop"), onClick: () => timers.stop(timer.id) }, { duration: 30000 });
});

// --- Hors ligne : un bandeau le signale ; les pages déjà vues viennent du cache.
const offlineBanner = document.getElementById("offline");
function showConnectivity() {
  offlineBanner.hidden = navigator.onLine;
}
window.addEventListener("online", showConnectivity);
window.addEventListener("offline", showConnectivity);

const CACHE_PREFIX = "popote-";
async function clearCaches() {
  if (!("caches" in window)) return;
  const keys = await caches.keys();
  await Promise.all(keys.filter((key) => key.startsWith(CACHE_PREFIX)).map((key) => caches.delete(key)));
}

// Les données gardées hors ligne appartiennent à une personne : on les efface si une autre se connecte.
const USER_KEY = "popote.user";
async function rememberUser(id) {
  try {
    const previous = localStorage.getItem(USER_KEY);
    if (previous && previous !== String(id)) await clearCaches();
    localStorage.setItem(USER_KEY, String(id));
  } catch {
    // Stockage indisponible : rien à comparer.
  }
}

function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  navigator.serviceWorker.register("/sw.js").catch(() => {
    // Sans service worker, l'application marche, mais pas hors ligne.
  });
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
    await clearCaches().catch(() => {});
    try {
      localStorage.removeItem(USER_KEY);
    } catch {
      // Rien à effacer.
    }
    state.profile = null;
    location.hash = "#/deconnecte";
  }
}

// --- Rendu.
function currentRoute() {
  const [rawPath, rawQuery = ""] = location.hash.replace(/^#\/?/, "").split("?");
  const path = rawPath.replace(/\/$/, "");
  for (const route of ROUTES) {
    const match = path.match(route.path);
    if (match) return { path, route, params: match.slice(1), query: new URLSearchParams(rawQuery) };
  }
  return { path: "", route: ROUTES[0], params: [], query: new URLSearchParams() };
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

function errorView(error) {
  const missing = error instanceof ApiError && error.status === 404;
  return h(
    "div",
    { class: "card empty", role: "alert" },
    h("p", {}, t(missing ? "error.notfound" : "error.server")),
    h("a", { class: "btn btn--secondary", href: "#/" }, t("nav.home")),
  );
}

let renderToken = 0;
// Nettoyages demandés par la vue affichée (écran allumé, écouteurs), faits avant la suivante.
let cleanups = [];
function leaveView() {
  for (const cleanup of cleanups.splice(0)) {
    try {
      cleanup();
    } catch {
      // Un nettoyage raté ne bloque pas la vue suivante.
    }
  }
}

function show(nodes, focusKey) {
  replaceChildren(viewElement, nodes);
  // Garde le focus clavier sur le même contrôle après un nouveau rendu.
  if (focusKey) viewElement.querySelector(`[data-focus-key="${CSS.escape(focusKey)}"]`)?.focus();
}

function render() {
  const { path, route, params, query } = currentRoute();
  if (!route.public && !state.profile) return;
  if (state.profile && !state.profile.settings.onboarded && path !== "bienvenue") {
    location.replace("#/bienvenue");
    return;
  }
  if (route.module && !moduleEnabled(route.module)) {
    location.replace("#/");
    return;
  }
  leaveView();
  const token = ++renderToken;
  const onLeave = (cleanup) => (token === renderToken ? cleanups.push(cleanup) : cleanup());
  const context = { profile: state.profile, state, params, query, changeSettings, changeModule, signOut, rerender: render, toast, onLeave };
  const focusKey = document.activeElement?.getAttribute("data-focus-key");
  viewElement.classList.toggle("view--bare", route.layout === "bare");
  viewElement.classList.toggle("view--flush", route.layout === "flush");
  viewElement.classList.toggle("view--full", route.layout === "full");
  navElement.hidden = route.layout === "bare" || route.layout === "full";
  if (!navElement.hidden) renderNav(route.nav);
  const titleKey = route.title ?? (route.nav ? `nav.${route.nav}` : null);
  document.title = titleKey ? `${t(titleKey)} · ${t("app.name")}` : t("app.name");

  const result = route.view(context);
  if (!(result instanceof Promise)) {
    show(result, focusKey);
    return;
  }
  // Vue qui charge ses données : message d'attente si cela dure.
  const waiting = setTimeout(() => {
    if (token === renderToken) show(h("p", { class: "loading muted", role: "status" }, t("common.loading")));
  }, 250);
  result
    .then((nodes) => token === renderToken && show(nodes, focusKey))
    .catch((error) => {
      if (token !== renderToken) return;
      if (error instanceof ApiError && error.status === 401) location.assign("/auth/login");
      else show(errorView(error));
    })
    .finally(() => clearTimeout(waiting));
}

let lastPath = null;
window.addEventListener("hashchange", () => {
  const { path } = currentRoute();
  state.previousPath = lastPath;
  render();
  if (path !== lastPath) {
    viewElement.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
  lastPath = path;
});

async function start() {
  restoreAppearance();
  showConnectivity();
  registerServiceWorker();
  await loadMessages("fr");
  translatePage();
  const { route } = currentRoute();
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
  await rememberUser(state.profile.user.id);
  lastPath = currentRoute().path;
  render();
}

start();
