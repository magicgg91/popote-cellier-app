// Coquille de l'application : profil, apparence, navigation entre les vues.
import { ApiError, getProfile, getUpdate, logout, saveModule, saveSettings } from "./api.js";
import { sendPendingChangelog } from "./changelog.js";
import { addRecipeHash } from "./views/recipe-add.js";
import { h, icon, replaceChildren } from "./dom.js";
import { getLocale, loadMessages, rememberedLanguage, resolveLanguage, t, tn, translatePage, useLanguage } from "./i18n.js";
import { offlineStatus, onOfflineChange, pending, startOffline } from "./offline.js";
import { disablePush } from "./push.js";
import * as timers from "./timers.js";
import { authorizeView, rememberNext, takeNext } from "./views/assistants.js";
import { loginView } from "./views/login.js";
import { homeView } from "./views/home.js";
import { confirmAction, splitWanted } from "./recipe-ui.js";
import { signedOutView } from "./views/signed-out.js";
import { welcomeView } from "./views/welcome.js";

// Vues chargées à la demande : le premier écran ne télécharge que ce qu'il montre (PERF-03).
// Une vue déjà chargée s'affiche ensuite sans attente, comme avant.
function lazy(load, name) {
  let view = null;
  return (context) => (view ? view(context) : load().then((module) => (view = module[name])(context)));
}
const accountNewView = lazy(() => import("./views/accounts.js"), "accountNewView");
const accountView = lazy(() => import("./views/accounts.js"), "accountView");
const accountsView = lazy(() => import("./views/accounts.js"), "accountsView");
const preparationsView = lazy(() => import("./views/preparations.js"), "preparationsView");
const restoreView = lazy(() => import("./views/restore.js"), "restoreView");
const cellarItemView = lazy(() => import("./views/cellar-item.js"), "cellarItemView");
const cellarSettingsView = lazy(() => import("./views/cellar-settings.js"), "cellarSettingsView");
const cellarImportView = lazy(() => import("./views/cellar-import.js"), "cellarImportView");
const cellarCompleteView = lazy(() => import("./views/cellar-complete.js"), "cellarCompleteView");
const cellarView = lazy(() => import("./views/cellar.js"), "cellarView");
const cellarAddView = lazy(() => import("./views/cellar-form.js"), "cellarAddView");
const cellarEditView = lazy(() => import("./views/cellar-form.js"), "cellarEditView");
const changelogView = lazy(() => import("./views/changelog.js"), "changelogView");
const cellarPlacesView = lazy(() => import("./views/cellar-places.js"), "cellarPlacesView");
const cellarPlaceView = lazy(() => import("./views/cellar-places.js"), "cellarPlaceView");
const connectionsView = lazy(() => import("./views/connections.js"), "connectionsView");
const cookingView = lazy(() => import("./views/cooking.js"), "cookingView");
const planningSettingsView = lazy(() => import("./views/planning.js"), "planningSettingsView");
const planningView = lazy(() => import("./views/planning.js"), "planningView");
const mealShoppingView = lazy(() => import("./views/planning-shopping.js"), "mealShoppingView");
const planningShoppingView = lazy(() => import("./views/planning-shopping.js"), "planningShoppingView");
const publicLinksView = lazy(() => import("./views/public-links.js"), "publicLinksView");
const guideView = lazy(() => import("./views/guide.js"), "guideView");
const homeEditView = lazy(() => import("./views/home-edit.js"), "homeEditView");
const importView = lazy(() => import("./views/import.js"), "importView");
const notificationSettingsView = lazy(() => import("./views/notifications.js"), "notificationSettingsView");
const notificationsView = lazy(() => import("./views/notifications.js"), "notificationsView");
const offlinePendingView = lazy(() => import("./views/offline.js"), "offlinePendingView");
const offlineSettingsView = lazy(() => import("./views/offline.js"), "offlineSettingsView");
const householdsView = lazy(() => import("./views/households.js"), "householdsView");
const householdView = lazy(() => import("./views/households.js"), "householdView");
const memberAccessView = lazy(() => import("./views/households.js"), "memberAccessView");
const requestAccessView = lazy(() => import("./views/households.js"), "requestAccessView");
const recipeEditView = lazy(() => import("./views/recipe-edit.js"), "recipeEditView");
const recipeDeductView = lazy(() => import("./views/recipe-stock.js"), "recipeDeductView");
const recipeMissingView = lazy(() => import("./views/recipe-stock.js"), "recipeMissingView");
const recipeView = lazy(() => import("./views/recipe.js"), "recipeView");
const recipesView = lazy(() => import("./views/recipes.js"), "recipesView");
const passwordView = lazy(() => import("./views/security.js"), "passwordView");
const totpView = lazy(() => import("./views/security.js"), "totpView");
const aboutView = lazy(() => import("./views/settings.js"), "aboutView");
const appearanceView = lazy(() => import("./views/settings.js"), "appearanceView");
const modulesView = lazy(() => import("./views/settings.js"), "modulesView");
const myAccountView = lazy(() => import("./views/settings.js"), "myAccountView");
const settingsView = lazy(() => import("./views/settings.js"), "settingsView");
const mealEditView = lazy(() => import("./views/meals.js"), "mealEditView");
const mealView = lazy(() => import("./views/meals.js"), "mealView");
const mealsView = lazy(() => import("./views/meals.js"), "mealsView");
const listoElsewhereView = lazy(() => import("./views/listo-settings.js"), "listoElsewhereView");
const stockProductView = lazy(() => import("./views/stock.js"), "stockProductView");
const stockQuickView = lazy(() => import("./views/stock.js"), "stockQuickView");
const stockScanView = lazy(() => import("./views/stock.js"), "stockScanView");
const stockView = lazy(() => import("./views/stock.js"), "stockView");

// Chaque route : un motif sur le chemin après « #/ », la vue, l'onglet actif.
// layout « bare » : sans barre de navigation sur téléphone (« rail » : avec le menu latéral
// sur tablette et ordinateur) ; « flush » : sans marges en haut ; « full » : plein écran.
// wide : contenu plus large sur grand écran. split : sur ordinateur, liste des recettes
// à gauche et fiche à droite (« list » : la liste seule, « detail » : une fiche ouverte),
// sauf si la personne a choisi d'ouvrir les fiches en grand.
const ROUTES = [
  { path: /^$/, view: homeView, nav: "home", wide: true },
  { path: /^accueil\/modifier$/, redirect: "#/reglages/accueil" },
  { path: /^recettes$/, view: recipesView, nav: "recipes", module: "recipes", wide: true, split: "list" },
  { path: /^chercher$/, view: (context) => recipesView({ ...context, search: true }), nav: "search", module: "recipes", split: "list" },
  // Un seul « + » : l'onglet d'ajout choisi la dernière fois (Importer ou À la main).
  { path: /^recettes\/ajouter$/, redirect: () => addRecipeHash() },
  { path: /^importer$/, view: importView, nav: "recipes", module: "recipes", title: "recipes.add" },
  { path: /^importer\/relecture$/, view: (context) => recipeEditView({ ...context, mode: "import" }), nav: "recipes", module: "recipes", layout: "bare", rail: true, wide: true, title: "edit.title.import" },
  { path: /^recettes\/nouvelle$/, view: (context) => recipeEditView({ ...context, mode: "new" }), nav: "recipes", module: "recipes", wide: true, title: "edit.title.new" },
  { path: /^recettes\/(\d+)$/, view: recipeView, nav: "recipes", module: "recipes", layout: "flush", wide: true, split: "detail", title: "nav.recipes" },
  { path: /^recettes\/(\d+)\/cuisine$/, view: cookingView, module: "recipes", layout: "full", title: "cook.title" },
  { path: /^recettes\/(\d+)\/vins$/, view: (context) => import("./views/pairing.js").then(({ recipeWinesView }) => recipeWinesView(context)), nav: "recipes", module: "cellar", title: "pairing.drink" },
  { path: /^recettes\/(\d+)\/stock$/, view: recipeMissingView, nav: "recipes", module: "stock", title: "stock.recipe.title" },
  { path: /^recettes\/(\d+)\/retrait$/, view: recipeDeductView, nav: "recipes", module: "stock", title: "stock.deduct.title" },
  { path: /^recettes\/(\d+)\/modifier$/, view: (context) => recipeEditView({ ...context, mode: "edit" }), nav: "recipes", module: "recipes", layout: "bare", rail: true, wide: true, title: "edit.title.edit" },
  { path: /^recettes\/(\d+)\/variante$/, view: (context) => recipeEditView({ ...context, mode: "variant" }), nav: "recipes", module: "recipes", layout: "bare", rail: true, wide: true, title: "edit.title.variant" },
  // Planning : un onglet de Recettes ; sans le module Recettes, une entrée de la barre.
  { path: /^semaine$/, view: planningView, nav: "planning", module: "planning", wide: true, title: "nav.planning" },
  { path: /^semaine\/courses$/, view: planningShoppingView, nav: "planning", module: "planning", title: "planning.shopping.title" },
  // Repas partagés : un onglet de Recettes ; sans le module Recettes, une entrée de la barre.
  { path: /^repas$/, view: mealsView, nav: "meals", module: "meals", title: "meals.title" },
  { path: /^repas\/nouveau$/, view: (context) => mealEditView({ ...context, mode: "new" }), nav: "meals", module: "meals", title: "meals.new" },
  { path: /^repas\/(\d+)$/, view: mealView, nav: "meals", module: "meals", title: "meals.title" },
  { path: /^repas\/(\d+)\/courses$/, view: mealShoppingView, nav: "meals", module: "meals", title: "meals.shopping.title" },
  { path: /^repas\/(\d+)\/modifier$/, view: (context) => mealEditView({ ...context, mode: "edit" }), nav: "meals", module: "meals", title: "meals.edit" },
  { path: /^stock$/, view: stockView, nav: "stock", module: "stock" },
  { path: /^stock\/scanner$/, view: stockScanView, nav: "stock", module: "stock", title: "stock.scan.title" },
  { path: /^stock\/saisie$/, view: stockQuickView, nav: "stock", module: "stock", title: "stock.quick.title" },
  { path: /^stock\/nouveau$/, view: (context) => stockProductView({ ...context, mode: "new" }), nav: "stock", module: "stock", title: "stock.add" },
  { path: /^stock\/(\d+)$/, view: (context) => stockProductView({ ...context, mode: "edit" }), nav: "stock", module: "stock", title: "stock.title" },
  { path: /^cave$/, view: cellarView, nav: "cellar", module: "cellar", wide: true },
  { path: /^cave\/ajouter$/, view: cellarAddView, nav: "cellar", module: "cellar", title: "cellar.add", wide: true },
  { path: /^cave\/reglages$/, redirect: "#/reglages/modules/cave" },
  { path: /^cave\/completer$/, view: cellarCompleteView, nav: "cellar", module: "cellar", title: "cellar.todo.title" },
  { path: /^cave\/emplacements$/, view: cellarPlacesView, nav: "cellar", module: "cellar", title: "cellar.places.title" },
  { path: /^cave\/emplacements\/(\d+)$/, view: cellarPlaceView, nav: "cellar", module: "cellar", wide: true, title: "cellar.places.title" },
  { path: /^cave\/(\d+)$/, view: cellarItemView, nav: "cellar", module: "cellar", wide: true, title: "cellar.title" },
  { path: /^cave\/(\d+)\/modifier$/, view: cellarEditView, nav: "cellar", module: "cellar", title: "cellar.edit", wide: true },
  { path: /^statistiques$/, view: (context) => import("./views/stats.js").then(({ statsView }) => statsView(context)), nav: "stats", wide: true, title: "stats.title" },
  { path: /^notifications$/, view: notificationsView, nav: "home", title: "notif.title" },
  { path: /^reglages$/, view: settingsView, nav: "settings" },
  { path: /^reglages\/notifications$/, view: notificationSettingsView, nav: "settings", title: "notif.settings.title" },
  { path: /^reglages\/hors-ligne$/, view: offlineSettingsView, nav: "settings", title: "offline.title" },
  { path: /^reglages\/hors-ligne\/attente$/, view: offlinePendingView, nav: "settings", title: "offline.pending.title" },
  { path: /^reglages\/accueil$/, view: homeEditView, nav: "settings", title: "home.edit" },
  { path: /^reglages\/securite$/, redirect: "#/reglages/compte" },
  { path: /^reglages\/compte$/, view: myAccountView, nav: "settings", title: "settings.account" },
  { path: /^reglages\/compte\/apparence$/, view: appearanceView, nav: "settings", title: "settings.appearance" },
  { path: /^reglages\/compte\/mot-de-passe$/, view: passwordView, nav: "settings", title: "security.password" },
  { path: /^reglages\/compte\/double-authentification$/, view: totpView, nav: "settings", title: "security.totp" },
  { path: /^reglages\/modules$/, view: modulesView, nav: "settings", title: "settings.modules" },
  { path: /^reglages\/modules\/cave$/, view: cellarSettingsView, nav: "settings", module: "cellar", title: "module.cellar" },
  { path: /^reglages\/modules\/cave\/importer$/, view: cellarImportView, nav: "settings", module: "cellar", title: "cellar.import.title" },
  { path: /^reglages\/modules\/planning$/, view: planningSettingsView, nav: "settings", module: "planning", title: "module.planning" },
  { path: /^reglages\/apropos$/, view: aboutView, nav: "settings", title: "about.title" },
  { path: /^reglages\/apropos\/nouveautes$/, view: changelogView, nav: "settings", title: "changelog.title" },
  { path: /^reglages\/connexions$/, view: connectionsView, nav: "settings", title: "connections.title" },
  { path: /^reglages\/listo$/, redirect: "#/reglages/connexions?listo" },
  { path: /^reglages\/lecture-etiquettes$/, redirect: "#/reglages/modules/cave" },
  { path: /^reglages\/liens$/, view: publicLinksView, nav: "settings", title: "links.title" },
  { path: /^reglages\/foyers$/, view: householdsView, nav: "settings", title: "households.title" },
  { path: /^reglages\/foyers\/(\d+)$/, view: householdView, nav: "settings", title: "households.title" },
  { path: /^reglages\/foyers\/(\d+)\/personnes\/(\d+)$/, view: memberAccessView, nav: "settings", title: "households.title" },
  { path: /^reglages\/foyers\/(\d+)\/demande\/(\d+)$/, view: requestAccessView, nav: "settings", title: "households.title" },
  { path: /^aide$/, view: guideView, nav: "settings", title: "help.title" },
  { path: /^aide\/([a-z0-9-]+)$/, view: guideView, nav: "settings", title: "help.title" },
  { path: /^reglages\/comptes$/, view: accountsView, nav: "settings", admin: true, title: "admin.title" },
  { path: /^reglages\/modele-maison$/, redirect: "#/reglages/connexions?modele" },
  { path: /^reglages\/comptes\/nouveau$/, view: accountNewView, nav: "settings", admin: true, title: "accounts.add" },
  { path: /^reglages\/comptes\/preparations$/, view: preparationsView, nav: "settings", admin: true, title: "prep.title" },
  { path: /^reglages\/comptes\/restauration$/, view: restoreView, nav: "settings", admin: true, title: "restore.title" },
  { path: /^reglages\/comptes\/(\d+)$/, view: accountView, nav: "settings", admin: true, title: "accounts.account" },
  { path: /^bienvenue$/, view: welcomeView, layout: "bare" },
  { path: /^deconnecte$/, view: signedOutView, layout: "bare", public: true },
  { path: /^listo-fin$/, view: listoElsewhereView, layout: "bare", public: true, title: "listo.title" },
  // Accord donné à un assistant IA (porte MCP), ouvert depuis l'assistant.
  { path: /^autoriser\/([A-Za-z0-9_-]+)$/, view: authorizeView, layout: "bare", title: "assistants.authorize.title" },
  { path: /^connexion$/, view: loginView, layout: "bare", public: true, title: "auth.login.title" },
];
const NAV = [
  { id: "home", href: "#/", icon: "home" },
  { id: "recipes", href: "#/recettes", icon: "book", module: "recipes" },
  // La semaine est un onglet de Recettes ; sans ce module, elle a sa place dans la barre.
  { id: "planning", href: "#/semaine", icon: "calendar", module: "planning", unless: "recipes" },
  { id: "meals", href: "#/repas", icon: "users", module: "meals", unless: "recipes" },
  { id: "stock", href: "#/stock", icon: "basket", module: "stock" },
  { id: "cellar", href: "#/cave", icon: "wine", module: "cellar" },
  // Statistiques : visibles dès que la cave ou les recettes sont actives.
  { id: "stats", href: "#/statistiques", icon: "chart", module: ["cellar", "recipes"] },
  // Sur téléphone, la recherche passe dans l'en-tête de l'accueil (loupe) ; le menu latéral la garde.
  { id: "search", href: "#/chercher", icon: "search", module: "recipes", wideOnly: true },
  { id: "settings", href: "#/reglages", icon: "sliders" },
];
const APPEARANCE_KEY = "popote.appearance";

const appElement = document.querySelector(".app");
const viewElement = document.getElementById("view");
const navElement = document.getElementById("nav");
const state = { profile: null };
// Écran assez large pour la liste et la fiche côte à côte.
const SPLIT_QUERY = matchMedia("(min-width: 1200px)");

// --- Apparence : appliquée tout de suite, mémorisée sur l'appareil pour éviter un flash au chargement.
// Barre du navigateur et du système : même couleur que le fond de la page (teinté par l'accent).
function syncThemeColor() {
  const color = getComputedStyle(document.body).backgroundColor;
  for (const meta of document.querySelectorAll('meta[name="theme-color"]')) {
    meta.removeAttribute("media");
    meta.content = color;
  }
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", syncThemeColor);

function applyAppearance({ theme, accent }) {
  document.documentElement.dataset.theme = theme;
  document.documentElement.dataset.accent = accent;
  syncThemeColor();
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

// --- Messages éphémères. Le texte est aussi écrit dans une région « live » toujours présente
// (#announcer), que les lecteurs d'écran annoncent de façon fiable (VoiceOver compris).
// Un message avec une action reste 20 s, et le décompte s'arrête tant que le doigt, la souris
// ou le focus sont dessus.
let toastTimer;
function announce(message) {
  const region = document.getElementById("announcer");
  if (!region) return;
  region.textContent = "";
  setTimeout(() => (region.textContent = message), 50);
}

function toast(message, action, { duration } = {}) {
  document.querySelector(".toast")?.remove();
  clearTimeout(toastTimer);
  const element = h(
    "div",
    { class: "toast" },
    h("span", {}, message),
    action &&
      h("button", {
        type: "button",
        class: "toast__action",
        onClick: () => {
          clearTimeout(toastTimer);
          element.remove();
          action.onClick();
        },
      }, action.label),
  );
  const delay = duration ?? (action ? 20000 : 5000);
  const hold = () => clearTimeout(toastTimer);
  const resume = () => {
    clearTimeout(toastTimer);
    if (element.matches(":hover") || element.contains(document.activeElement)) return;
    toastTimer = setTimeout(() => element.remove(), delay);
  };
  element.addEventListener("pointerenter", hold);
  element.addEventListener("focusin", hold);
  element.addEventListener("pointerleave", resume);
  element.addEventListener("focusout", () => setTimeout(resume));
  document.body.append(element);
  announce(action ? `${message} ${action.label}` : message);
  toastTimer = setTimeout(() => element.remove(), delay);
}

// --- Minuteurs : l'alarme s'entend et s'affiche sur toutes les pages.
timers.setAlarmHandler((timer) => {
  toast(t("timer.done", { label: timer.label }), { label: t("timer.stop"), onClick: () => timers.stop(timer.id) }, { duration: 30000 });
});

// --- Hors ligne : un bandeau le signale, avec la date des données gardées et les
// modifications en attente du réseau (offline.js).
const offlineBanner = document.getElementById("offline");
function keptDate(text) {
  const date = new Date(text);
  if (Number.isNaN(date.getTime())) return t("offline.banner.kept");
  return t("offline.banner.data", { date: new Intl.DateTimeFormat(getLocale(), { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(date) });
}
function showConnectivity() {
  const status = offlineStatus();
  const parts = [];
  if (!status.online) parts.push(t("offline.banner.offline"));
  if (status.stale !== null && !status.pending) parts.push(keptDate(status.stale));
  if (status.pending) parts.push(h("a", { href: "#/reglages/hors-ligne/attente" }, tn("offline.banner.pending", status.pending, { n: status.pending })));
  if (status.conflicts) parts.push(h("a", { href: "#/reglages/hors-ligne/attente" }, tn("offline.banner.conflicts", status.conflicts, { n: status.conflicts })));
  offlineBanner.hidden = !parts.length;
  replaceChildren(offlineBanner, parts.length && icon("cloud-off", "icon--sm"), parts.flatMap((part, index) => (index ? [" · ", part] : [part])));
}
window.addEventListener("online", showConnectivity);
window.addEventListener("offline", showConnectivity);
onOfflineChange(showConnectivity);
// Modifications parties au retour du réseau : on le dit, et l'écran est relu.
window.addEventListener("popote:synced", (event) => {
  const { sent, failed } = event.detail;
  if (failed) toast(tn("offline.synced.failed", failed, { n: failed }), { label: t("offline.see"), onClick: () => (location.hash = "#/reglages/hors-ligne/attente") });
  else toast(tn("offline.synced", sent, { n: sent }));
  if (state.profile) render();
});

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

// Nouvelle version : le navigateur ne la cherche qu'au chargement d'une page, or l'appli change
// d'écran sans recharger et reste souvent ouverte des jours. On la cherche donc au retour sur
// l'appli (toutes les 5 min au plus) et toutes les heures : un seul petit fichier, sw.js.
const UPDATE_GAP = 5 * 60 * 1000;
const UPDATE_EVERY = 60 * 60 * 1000;
let updateReady = false;

// Recharger sans rien perdre : pas de fenêtre ouverte ni de champ de saisie à l'écran
// (la recherche mise à part, retrouvée dans l'adresse), et pas en mode cuisine.
function quietScreen() {
  if (/\/cuisine$/.test(currentRoute().path)) return false;
  return !document.querySelector("dialog[open], .action-menu") && !viewElement.querySelector("textarea, select, input:not([type=search]):not([type=checkbox]):not([type=radio]):not([type=hidden])");
}

function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  // Une nouvelle version a pris la page : jamais l'ancien code et le nouveau mélangés. Le
  // rechargement attend le prochain changement d'écran, ou se fait tout de suite si l'écran
  // est sans saisie (ou quand l'appli passe en arrière-plan, dans ce même cas).
  let controlled = Boolean(navigator.serviceWorker.controller);
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (!controlled) {
      controlled = true;
      return;
    }
    if (updateReady) return;
    updateReady = true;
    if (quietScreen()) location.reload();
  });
  let lastCheck = Date.now();
  const check = (registration) => {
    lastCheck = Date.now();
    registration.update().catch(() => {});
  };
  navigator.serviceWorker.register("/sw.js").then((registration) => {
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        if (updateReady && quietScreen()) location.reload();
      } else if (Date.now() - lastCheck > UPDATE_GAP) check(registration);
    });
    setInterval(() => check(registration), UPDATE_EVERY);
  }, () => {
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
  if (changes.language) await useLanguage(changes.language);
  render();
  try {
    state.profile = await saveSettings(changes);
    if (goHome) location.hash = "#/";
  } catch (error) {
    state.profile.settings = previous;
    applyAppearance(previous);
    await useLanguage(previous.language);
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

// Connexion réussie (écran de connexion) : profil chargé, puis l'accueil.
async function signedIn() {
  state.profile = await getProfile();
  applyAppearance(state.profile.settings);
  await useLanguage(state.profile.settings.language);
  await rememberUser(state.profile.user.id);
  startOffline(state.profile.user.id);
  sendPendingChangelog(state.profile);
  watchUpdate();
  // Arrivée par l'écran « Autoriser » d'un assistant IA : on y revient.
  const next = takeNext() ?? "#/";
  if (location.hash === next) render();
  else location.hash = next;
}

// Ce qui reste sur l'appareil après la déconnexion : seulement l'apparence et la langue
// (réglages de l'appareil, utiles à l'écran de connexion). Le reste appartient à la personne.
const DEVICE_KEYS = new Set([APPEARANCE_KEY, "popote.language"]);
// Session expirée (keepQueue) : les modifications pas encore envoyées restent, rangées au nom
// de la personne ; elles partiront quand elle se reconnectera.
const QUEUE_KEY = /^popote\.offline\.(queue|conflicts)\./;
function forgetLocalData({ keepQueue = false } = {}) {
  for (const storage of [localStorage, sessionStorage]) {
    try {
      for (const key of Object.keys(storage)) {
        if (!key.startsWith("popote.") || DEVICE_KEYS.has(key) || (keepQueue && QUEUE_KEY.test(key))) continue;
        storage.removeItem(key);
      }
    } catch {
      // Stockage indisponible : rien à effacer.
    }
  }
}

async function forgetDevice(options) {
  await clearCaches().catch(() => {});
  forgetLocalData(options);
  state.profile = null;
  watchUpdate();
}

async function signOut() {
  // Modifications faites hors ligne et pas encore envoyées : elles seraient perdues.
  const waiting = pending().length;
  if (waiting) {
    const go = await confirmAction({
      title: t("settings.logout.pending.title"),
      text: tn("settings.logout.pending.text", waiting, { n: waiting }),
      confirm: t("settings.logout"),
      danger: true,
    });
    if (!go) return;
  }
  // Les notifications de cet appareil s'arrêtent avec la session (le serveur le fait aussi).
  await disablePush().catch(() => {});
  try {
    await logout();
  } finally {
    await forgetDevice();
    location.hash = "#/deconnecte";
  }
}

// Session expirée ou fermée depuis un autre appareil, découverte au fil d'une action :
// retour à l'écran de connexion, puis à la page en cours.
let signingOut = false;
window.addEventListener("popote:unauthorized", async () => {
  if (!state.profile || signingOut) return;
  signingOut = true;
  try {
    if (currentRoute().route.public) return;
    const back = location.hash;
    await forgetDevice({ keepQueue: true });
    rememberNext(back);
    location.replace("#/connexion");
  } finally {
    signingOut = false;
  }
});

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

// Nouvelle version de Popote (administrateur) : un point sur Réglages, jusqu'à l'installation.
// L'état vient du serveur (réponse gardée quelques heures) ; À propos le tient aussi à jour.
let updateTimer = null;
function setUpdateAvailable(available) {
  if (state.updateAvailable === available) return;
  state.updateAvailable = available;
  if (!navElement.hidden && state.profile) renderNav(state.nav);
}
function watchUpdate() {
  clearInterval(updateTimer);
  updateTimer = null;
  if (!state.profile?.user.is_admin) {
    setUpdateAvailable(false);
    return;
  }
  const ask = () => getUpdate().then((update) => setUpdateAvailable(update.status === "available"), () => {});
  ask();
  updateTimer = setInterval(ask, UPDATE_EVERY);
}
window.addEventListener("popote:update", (event) => {
  if (state.profile?.user.is_admin && event.detail?.status && event.detail.status !== "unknown") setUpdateAvailable(event.detail.status === "available");
});

// Barre du bas sur téléphone, menu latéral sur tablette et ordinateur (même liste, autre style).
function renderNav(activeNav) {
  state.nav = activeNav;
  const items = NAV.filter((item) => (!item.module || [item.module].flat().some(moduleEnabled)) && !(item.unless && moduleEnabled(item.unless)));
  if (["planning", "meals"].includes(activeNav) && moduleEnabled("recipes")) activeNav = "recipes";
  replaceChildren(
    navElement,
    h("span", { class: "nav__brand" }, h("img", { src: "/icons/icon.svg", alt: "", width: "36", height: "36" }), t("app.name")),
    items.map((item) =>
      h(
        "a",
        {
          href: item.href, class: item.id === "settings" ? "nav__end" : item.wideOnly ? "nav__wide" : null, "aria-current": item.id === activeNav ? "page" : null,
          "aria-label": item.id === "settings" && state.updateAvailable ? t("nav.settings.update") : null,
        },
        item.id === "settings" && state.updateAvailable
          ? h("span", { class: "nav__icon" }, icon(item.icon), h("span", { class: "nav__dot" }))
          : icon(item.icon),
        h("span", {}, t(`nav.${item.id}`)),
      ),
    ),
  );
}

// Erreur du serveur ou du réseau, ou erreur du code de l'appli (souvent deux versions mélangées).
const serverFailure = (error) => error instanceof ApiError || Boolean(error?.network);

// Erreur du code : une seule fois par minute, on demande la nouvelle version et on recharge.
const RECOVER_KEY = "popote-recover";
function recoverOnce() {
  try {
    const last = Number(sessionStorage.getItem(RECOVER_KEY));
    if (last && Date.now() - last < 60000) return false;
    sessionStorage.setItem(RECOVER_KEY, String(Date.now()));
  } catch {
    return false;
  }
  const update = navigator.serviceWorker?.getRegistration().then((registration) => registration?.update());
  Promise.resolve(update).catch(() => {}).finally(() => location.reload());
  return true;
}

function errorView(error) {
  const missing = error instanceof ApiError && error.status === 404;
  if (serverFailure(error)) {
    return h(
      "div",
      { class: "card empty", role: "alert" },
      h("p", {}, t(missing ? "error.notfound" : "error.server")),
      h("a", { class: "btn btn--secondary", href: "#/" }, t("nav.home")),
    );
  }
  console.error(error);
  if (recoverOnce()) return h("p", { class: "loading muted", role: "status" }, t("error.app.recovering"));
  return h(
    "div",
    { class: "card empty", role: "alert" },
    h("p", {}, t("error.app")),
    h(
      "div",
      { class: "row-actions" },
      h("button", { type: "button", class: "btn btn--primary", onClick: () => location.reload() }, t("error.app.reload")),
      h("a", { class: "btn btn--secondary", href: "#/" }, t("nav.home")),
    ),
  );
}

// --- Retour arrière : chaque entrée de l'historique garde sa position de défilement et, si
// la vue le demande, l'état de sa liste (filtres, recherche). Une page ouverte par un lien
// part du haut ; une page retrouvée par « Retour » revient où on l'avait laissée.
history.scrollRestoration = "manual";
const PAGES_KEY = "popote.pages";
const PAGES_MAX = 50;
const pages = (() => {
  try {
    return new Map(JSON.parse(sessionStorage.getItem(PAGES_KEY)) ?? []);
  } catch {
    return new Map();
  }
})();
let pageKey = null;

function savePages() {
  while (pages.size > PAGES_MAX) pages.delete(pages.keys().next().value);
  try {
    sessionStorage.setItem(PAGES_KEY, JSON.stringify([...pages]));
  } catch {
    // Sans stockage de session, la mémoire reste le temps de l'onglet.
  }
}

// Clé de l'entrée d'historique courante, posée dans son état à la première visite, avec
// la page d'où l'on venait (`from`) : un « < » qui y mène revient en arrière.
function entryKey(from = null) {
  const known = history.state?.popotePage;
  if (known) return known;
  const key = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
  history.replaceState({ ...(history.state ?? {}), popotePage: key, popoteFrom: from }, "");
  return key;
}

// « < » d'un en-tête vers la page précédente : retour arrière plutôt qu'une nouvelle entrée,
// pour retrouver la liste au même endroit (sur iPhone, c'est le geste habituel dans l'appli).
document.addEventListener("click", (event) => {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const link = event.target.closest?.("a[href^='#/']");
  if (!link?.querySelector("use[href='#i-chev-l']")) return;
  const target = link.getAttribute("href").replace(/^#\/?/, "").split("?")[0].replace(/\/$/, "");
  const from = history.state?.popoteFrom;
  if (from == null || from !== target) return;
  event.preventDefault();
  history.back();
});

function pageMemory(key) {
  if (!pages.has(key)) pages.set(key, {});
  return pages.get(key);
}

// Défile jusqu'à « y » dès que la page est assez haute (une liste peut finir de se remplir
// après coup) ; abandonne si la personne fait défiler elle-même ou au bout de 3 s.
let restoring = 0;
function restoreScroll(y) {
  const token = ++restoring;
  const started = performance.now();
  const stop = () => {
    if (token === restoring) restoring++;
  };
  for (const type of ["wheel", "touchstart", "keydown"]) window.addEventListener(type, stop, { once: true, passive: true });
  const step = () => {
    if (token !== restoring) return;
    const max = document.documentElement.scrollHeight - window.innerHeight;
    window.scrollTo(0, Math.min(y, Math.max(max, 0)));
    if (max < y && performance.now() - started < 3000) requestAnimationFrame(step);
    else stop();
  };
  step();
}

let renderToken = 0;
// Position à retrouver une fois la vue affichée (retour arrière), sinon null.
let pendingScroll = null;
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

// Affiche le résultat d'une vue dans « target », avec un message d'attente si elle charge.
// « alive » dit si ce résultat est toujours attendu (on a pu changer de page entre-temps).
function deliver(result, target, alive, onNodes) {
  if (!(result instanceof Promise)) {
    onNodes(result);
    return;
  }
  const waiting = setTimeout(() => {
    if (alive()) replaceChildren(target, h("p", { class: "loading muted", role: "status" }, t("common.loading")));
  }, 250);
  result
    .then((nodes) => alive() && onNodes(nodes))
    .catch((error) => {
      if (!alive()) return;
      if (error instanceof ApiError && error.status === 401) {
        rememberNext(location.hash);
        location.replace("#/connexion");
      } else replaceChildren(target, errorView(error));
    })
    .finally(() => clearTimeout(waiting));
}

// --- Liste et fiche côte à côte (ordinateur). La liste reste en place quand on passe
// d'une fiche à l'autre : on garde la recherche, les filtres et la position.
let split = null;

function markSelected() {
  const current = location.hash.split("?")[0];
  for (const card of split.list.querySelectorAll(".recipe-card")) {
    if (card.getAttribute("href") === current) card.setAttribute("aria-current", "page");
    else card.removeAttribute("aria-current");
  }
}

function renderSplit(route, context, token, focusKey) {
  const alive = () => token === renderToken;
  const pane = { ...context, pane: true };
  if (!(route.split === "detail" && split && viewElement.contains(split.root))) {
    const list = h("section", { class: "split__list", "aria-label": t("recipes.title") });
    const detail = h("section", { class: "split__detail", "aria-live": "polite" });
    const current = { root: h("div", { class: "split" }, list, detail), list, detail };
    split = current;
    show(current.root);
    const listResult = route.split === "list" ? route.view(pane) : recipesView({ ...pane, query: new URLSearchParams() });
    deliver(listResult, list, () => split === current, (nodes) => {
      replaceChildren(list, nodes);
      markSelected();
      if (focusKey) list.querySelector(`[data-focus-key="${CSS.escape(focusKey)}"]`)?.focus();
    });
  } else markSelected();
  const { detail } = split;
  if (route.split === "list") {
    replaceChildren(detail, h("div", { class: "split__empty muted" }, icon("book", "icon--lg"), h("p", {}, t("recipes.pick"))));
    return;
  }
  deliver(route.view(pane), detail, alive, (nodes) => {
    replaceChildren(detail, nodes);
    detail.scrollTop = 0;
  });
}

function render() {
  const scrollBack = pendingScroll;
  pendingScroll = null;
  // Bandeau hors ligne : ses textes suivent la langue chargée.
  showConnectivity();
  const { path, route, params, query } = currentRoute();
  if (route.redirect) {
    location.replace(typeof route.redirect === "function" ? route.redirect() : route.redirect);
    return;
  }
  if (!route.public && !state.profile) return;
  if (state.profile && !state.profile.settings.onboarded && path !== "bienvenue") {
    location.replace("#/bienvenue");
    return;
  }
  if (route.admin && !state.profile.user.is_admin) {
    location.replace("#/reglages");
    return;
  }
  if (route.module && !moduleEnabled(route.module)) {
    location.replace("#/");
    return;
  }
  leaveView();
  const token = ++renderToken;
  const onLeave = (cleanup) => (token === renderToken ? cleanups.push(cleanup) : cleanup());
  const memory = pageMemory(pageKey ?? (pageKey = entryKey()));
  const remember = (view) => {
    memory.view = view;
    savePages();
  };
  const context = { profile: state.profile, state, params, query, changeSettings, changeModule, signOut, signedIn, rerender: render, toast, onLeave, remembered: memory.view ?? null, remember };
  const focusKey = document.activeElement?.getAttribute("data-focus-key");
  const splitMode = Boolean(route.split) && SPLIT_QUERY.matches && splitWanted();
  viewElement.classList.toggle("view--bare", route.layout === "bare");
  viewElement.classList.toggle("view--flush", route.layout === "flush" && !splitMode);
  viewElement.classList.toggle("view--full", route.layout === "full");
  viewElement.classList.toggle("view--wide", Boolean(route.wide) && !splitMode);
  viewElement.classList.toggle("view--split", splitMode);
  navElement.hidden = route.layout === "full" || (route.layout === "bare" && !route.rail);
  navElement.classList.toggle("nav--wide-only", route.layout === "bare");
  appElement.classList.toggle("app--nav", !navElement.hidden);
  if (!navElement.hidden) renderNav(route.nav);
  const titleKey = route.title ?? (route.nav ? `nav.${route.nav}` : null);
  document.title = titleKey ? `${t(titleKey)} · ${t("app.name")}` : t("app.name");

  if (splitMode) {
    renderSplit(route, context, token, focusKey);
    return;
  }
  split = null;
  deliver(route.view(context), viewElement, () => token === renderToken, (nodes) => {
    show(nodes, focusKey);
    if (scrollBack !== null) restoreScroll(scrollBack);
  });
}

// Passage d'une largeur à l'autre (fenêtre redimensionnée, tablette tournée).
SPLIT_QUERY.addEventListener("change", () => state.profile && render());

// « / » place le curseur dans la recherche de la page, comme sur bien des sites.
window.addEventListener("keydown", (event) => {
  if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.target.closest?.("input, textarea, select, [contenteditable]")) return;
  const input = viewElement.querySelector(".search__input");
  if (!input) return;
  event.preventDefault();
  input.focus();
  input.select();
});

let lastPath = null;
// Liens d'évitement : la navigation passe par le « # » de l'adresse, ils déplacent donc
// le focus eux-mêmes au lieu de changer l'adresse.
for (const link of document.querySelectorAll(".skip-link")) {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    const target = document.getElementById(link.getAttribute("href").slice(1));
    const focusable = target?.id === "nav" ? target.querySelector("a, button") : target;
    focusable?.focus();
  });
}

window.addEventListener("hashchange", () => {
  // Nouvelle version en attente : l'écran demandé s'ouvre avec elle.
  if (updateReady) {
    location.reload();
    return;
  }
  const { path } = currentRoute();
  state.previousPath = lastPath;
  // Position de la page qu'on quitte, puis celle de la page retrouvée (Retour, Suivant).
  if (pageKey) pageMemory(pageKey).y = window.scrollY;
  const revisited = Boolean(history.state?.popotePage);
  pageKey = entryKey(lastPath);
  const saved = revisited ? pageMemory(pageKey).y : null;
  savePages();
  pendingScroll = saved > 0 ? saved : null;
  const goTop = pendingScroll === null && (path !== lastPath || revisited);
  render();
  if (path !== lastPath) viewElement.focus({ preventScroll: true });
  if (goTop) {
    restoring++;
    window.scrollTo(0, 0);
  }
  lastPath = path;
});
// Onglet quitté ou appli mise en arrière-plan : la position est gardée pour le retour.
window.addEventListener("pagehide", () => {
  if (!pageKey) return;
  pageMemory(pageKey).y = window.scrollY;
  savePages();
});

// Lien partagé depuis une autre appli (manifeste, « share_target ») : ouvert dans l'import.
function receiveShare() {
  const shared = new URLSearchParams(location.search);
  if (!["url", "text", "title"].some((key) => shared.has(key))) return;
  const query = new URLSearchParams();
  for (const key of ["url", "text"]) if (shared.get(key)) query.set(key, shared.get(key));
  history.replaceState(null, "", `${location.pathname}#/importer?${query}`);
}

async function start() {
  receiveShare();
  restoreAppearance();
  syncThemeColor();
  showConnectivity();
  registerServiceWorker();
  await loadMessages(resolveLanguage(rememberedLanguage()));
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
      rememberNext(location.hash);
      location.replace("#/connexion");
      return;
    }
    replaceChildren(viewElement, serverFailure(error) ? h("div", { class: "empty" }, h("p", {}, t("error.server"))) : errorView(error));
    return;
  }
  applyAppearance(state.profile.settings);
  await useLanguage(state.profile.settings.language);
  await rememberUser(state.profile.user.id);
  startOffline(state.profile.user.id);
  sendPendingChangelog(state.profile);
  watchUpdate();
  // Retour d'une connexion par le fournisseur OIDC, lancée depuis l'écran « Autoriser ».
  const next = takeNext();
  if (next) history.replaceState(null, "", next);
  lastPath = currentRoute().path;
  render();
}

start();
