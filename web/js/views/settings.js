// Réglages, sur le modèle de Listo : carte du compte, Général, Informations ;
// puis Mon compte, Modules et À propos.
import { checkUpdate, closeOtherSessions, getAbout, getAccount, getUpdate } from "../api.js";
import { changelogNews } from "../changelog.js";
import { confirmAction } from "../recipe-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLocale, t, tn } from "../i18n.js";
import { accentPicker, moduleSwitch, MODULE_ICONS, segmentedChoice, THEMES, themePicker } from "../components.js";

// Pastille « nouveautés à lire » : décorative, le texte voisin le dit.
const newDot = () => h("span", { class: "dot-new", "aria-hidden": "true" });

export function linkRow(href, iconName, title, hint, extra = null) {
  return h(
    "a",
    { class: "row row--link", href },
    h("span", { class: "module-icon module-icon--on" }, icon(iconName)),
    h("span", { class: "row__main" }, h("span", { class: "row__title" }, title), hint && h("span", { class: "muted small" }, hint)),
    extra,
    icon("chev-r", "muted"),
  );
}

// Téléchargement direct de l'archive : le navigateur l'enregistre sous le nom donné par le serveur.
export function exportRow(href, title, hint) {
  return h(
    "a",
    { class: "row row--link", href, download: "" },
    h("span", { class: "module-icon module-icon--on" }, icon("export")),
    h("span", { class: "row__main" }, h("span", { class: "row__title" }, title), h("span", { class: "muted small" }, hint)),
  );
}

export function settingsHead(title, back = "#/reglages") {
  return h(
    "header",
    { class: "page-head" },
    h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, h("h1", { class: "title" }, title)),
  );
}

export function section(id, title, ...content) {
  return h("section", { "aria-labelledby": id }, h("h2", { class: "section-title", id }, title), ...content);
}

const adminBadge = () => h("span", { class: "badge badge--icon" }, icon("shield", "icon--sm"), t("settings.role.admin.short"));
const initialOf = (name) => (name || "?").trim().charAt(0).toUpperCase();

function identity(user, sub, { link = false } = {}) {
  const content = [
    h("span", { class: "avatar avatar--lg", "aria-hidden": "true" }, initialOf(user.name)),
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, user.name), h("span", { class: "muted small" }, sub)),
    user.is_admin && adminBadge(),
  ];
  return link
    ? h("a", { class: "group row row--link row--profile", href: "#/reglages/compte" }, ...content, icon("chev-r", "muted"))
    : h("div", { class: "group row row--profile" }, ...content);
}

export function settingsView({ profile }) {
  const { user, modules } = profile;
  const used = modules.filter((module) => module.allowed).map((module) => t(`module.${module.id}`));
  const unread = changelogNews(profile.changelog).badge;
  // Liens publics : une recette ou une bouteille partagée ; seulement avec l'un de ces modules.
  const sharing = modules.some((module) => (module.id === "recipes" || module.id === "cellar") && module.enabled);
  return [
    h("header", { class: "page-head" }, h("h1", { class: "title page-head__text" }, t("settings.title"))),
    h(
      "div",
      { class: "stack stack--lg" },
      identity(user, t("settings.account"), { link: true }),
      section(
        "s-general",
        t("settings.general"),
        h(
          "div",
          { class: "group" },
          linkRow("#/reglages/accueil", "home", t("settings.home"), t("home.edit.hint")),
          linkRow("#/reglages/modules", "layers", t("settings.modules"), used.join(", ")),
          linkRow("#/reglages/notifications", "bell", t("notif.title"), t("notif.settings.hint")),
          linkRow("#/reglages/hors-ligne", "cloud-off", t("offline.title"), t("offline.hint")),
          linkRow("#/reglages/foyers", "users", t("households.title"), t("households.hint")),
          sharing && linkRow("#/reglages/liens", "send", t("links.title"), t("links.hint")),
          user.is_admin && linkRow("#/reglages/comptes", "shield", t("admin.title"), t(modules.some((module) => module.id === "cellar" && module.available) ? "admin.hint.house" : "admin.hint")),
        ),
      ),
      section(
        "s-info",
        t("settings.info"),
        h(
          "div",
          { class: "group" },
          linkRow("#/aide", "help", t("help.title"), t("help.guide.hint")),
          linkRow("#/reglages/apropos", "info", t("about.title"), unread && t("changelog.unread"), unread && newDot()),
        ),
      ),
    ),
  ];
}

// Mon compte : identité, sécurité, apparence, langue, Listo, mes données, déconnexion.
// Sessions ouvertes : leur nombre, et « Se déconnecter des autres appareils ».
function sessionsCard(account, toast) {
  const text = h("p", { class: "row__title" });
  const button = h("button", { type: "button", class: "btn btn--secondary btn--fit" }, t("security.sessions.close"));
  const draw = (count) => {
    text.textContent = tn("security.sessions.count", count, { count });
    button.disabled = count <= 1;
  };
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      draw((await closeOtherSessions()).sessions);
      toast(t("security.sessions.closed"));
    } catch {
      button.disabled = false;
      toast(t("error.server"));
    }
  });
  draw(account.sessions);
  return h("div", { class: "card stack stack--sm" }, text, h("div", {}, button));
}

export async function myAccountView({ profile, changeSettings, signOut, query, toast }) {
  const { user, settings } = profile;
  const account = await getAccount();
  // Retour du fournisseur d'identité après « Relier mon compte ».
  const linked = query?.get("oidc");
  if (linked) toast(t(linked === "linked" ? "security.oidc.done" : `security.oidc.fail.${["oidc_taken", "expired"].includes(linked) ? linked : "other"}`, { name: account.oidc?.name ?? "" }));
  const listoHint = t(profile.listo?.status === "connected" ? "listo.hint.connected" : "listo.hint");
  return [
    settingsHead(t("settings.account")),
    h(
      "div",
      { class: "stack stack--lg" },
      identity(user, t("settings.username", { username: user.username })),
      section(
        "me-security",
        t("settings.security"),
        h(
          "div",
          { class: "group" },
          linkRow("#/reglages/compte/mot-de-passe", "lock", t("security.password"), !account.password && t("security.password.hint.oidc", { name: account.oidc?.name ?? "" })),
          linkRow(
            "#/reglages/compte/double-authentification",
            "shield",
            t("security.totp"),
            t("security.totp.hint"),
            h("span", { class: account.totp ? "badge badge--success" : "badge" }, t(account.totp ? "security.totp.on" : "security.totp.off")),
          ),
        ),
        sessionsCard(account, toast),
      ),
      section(
        "me-appearance",
        t("settings.appearance"),
        h(
          "div",
          { class: "group" },
          linkRow(
            "#/reglages/compte/apparence",
            THEMES.find((theme) => theme.id === settings.theme)?.icon ?? "auto",
            t("settings.appearance"),
            `${t(`theme.${settings.theme}`)} · ${t(`accent.${settings.accent}`)}`,
            h("span", { class: "swatch swatch--dot", "data-value": settings.accent, "aria-hidden": "true" }),
          ),
        ),
      ),
      section(
        "me-language",
        t("settings.language"),
        h(
          "div",
          { class: "card" },
          segmentedChoice(
            t("settings.language"),
            ["auto", "fr", "en"].map((id) => ({ id, content: t(`language.${id}`) })),
            settings.language,
            (language) => changeSettings({ language }),
          ),
        ),
      ),
      section("me-connections", t("connections.title"), h("div", { class: "group" }, linkRow("#/reglages/connexions", "link", t("connections.title"), profile.modules.some((module) => module.id === "cellar" && module.allowed) ? t("connections.hint") : listoHint))),
      section(
        "me-data",
        t("settings.data"),
        h("div", { class: "group" }, exportRow("/api/export", t("settings.export"), t("settings.export.hint")), linkRow("#/aide/donnees", "shield", t("settings.privacy"), t("settings.privacy.hint"))),
        h("p", { class: "muted small section-help" }, t("settings.export.help")),
      ),
      h("button", { type: "button", class: "btn btn--secondary btn--block btn--lg", onClick: signOut }, icon("logout"), t("settings.logout")),
    ),
  ];
}

// Mon compte › Apparence : thème et couleur d'accent, sur leur propre page pour ne pas
// allonger Mon compte. Le choix s'applique tout de suite.
export function appearanceView({ profile, changeSettings }) {
  const { settings } = profile;
  return [
    settingsHead(t("settings.appearance"), "#/reglages/compte"),
    h(
      "div",
      { class: "stack stack--lg" },
      section("ap-theme", t("settings.theme"), h("div", { class: "card" }, themePicker(settings.theme, (theme) => changeSettings({ theme })))),
      section(
        "ap-accent",
        t("settings.accent"),
        h("div", { class: "card" }, accentPicker(settings.accent, (accent) => changeSettings({ accent }))),
      ),
    ),
  ];
}

// Modules : ceux que l'admin autorise ; chacun les affiche ou les masque pour lui.
export function modulesView({ profile, changeModule, changeSettings }) {
  const shown = profile.modules.filter((module) => module.allowed || !module.available);
  const cellar = profile.modules.find((module) => module.id === "cellar" && module.allowed && module.available);
  const planning = profile.modules.find((module) => module.id === "planning" && module.allowed && module.available);
  const recipes = profile.modules.find((module) => module.id === "recipes" && module.allowed && module.available);
  // Recettes : la nutrition s'affiche sous les ingrédients, pour cette personne seulement.
  const nutritionRow = () => h("div", { class: "row" },
    h("span", { class: "module-icon module-icon--on" }, icon(MODULE_ICONS.recipes)),
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title", id: "mod-nutrition" }, t("settings.modules.nutrition")), h("span", { class: "muted small" }, t("settings.modules.nutrition.hint"))),
    h("button", {
      type: "button", role: "switch", class: "switch", "aria-checked": String(Boolean(profile.settings.show_nutrition)), "aria-labelledby": "mod-nutrition", "data-focus-key": "mod-nutrition",
      onClick: () => changeSettings({ show_nutrition: !profile.settings.show_nutrition }),
    }));
  const settingsRow = (id, href) => h("a", { class: "row row--link", href },
    h("span", { class: "module-icon module-icon--on" }, icon(MODULE_ICONS[id])),
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t(`module.${id}`)), h("span", { class: "muted small" }, t(`settings.modules.${id}.hint`))),
    icon("chev-r", "muted"));
  return [
    settingsHead(t("settings.modules")),
    h(
      "div",
      { class: "stack stack--lg" },
      h(
        "div",
        { class: "group" },
        shown.map((module) =>
          h(
            "div",
            { class: module.available ? "row" : "row row--off" },
            h("span", { class: module.enabled ? "module-icon module-icon--on" : "module-icon" }, icon(MODULE_ICONS[module.id])),
            h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t(`module.${module.id}`)), h("span", { class: "muted small" }, t(`module.${module.id}.hint`))),
            moduleSwitch(module, changeModule),
          ),
        ),
      ),
      profile.modules.some((module) => module.available && !module.allowed) && h("p", { class: "muted small section-help" }, t("settings.modules.withdrawn")),
      // Les réglages propres à un module, quand il est actif.
      (recipes?.enabled || cellar?.enabled || planning?.enabled) && h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "mod-settings" },
        h("h2", { class: "section-title", id: "mod-settings" }, t("settings.modules.settings")),
        h("div", { class: "group" },
          recipes?.enabled && nutritionRow(),
          cellar?.enabled && settingsRow("cellar", "#/reglages/modules/cave"),
          planning?.enabled && settingsRow("planning", "#/reglages/modules/planning")),
      ),
    ),
  ];
}

const outside = { target: "_blank", rel: "noopener noreferrer" };

// « il y a 18 min », dans la langue de l'interface.
function since(iso) {
  const minutes = Math.round((Date.now() - Date.parse(iso)) / 60000);
  if (!(minutes >= 1)) return t("about.update.now");
  const format = new Intl.RelativeTimeFormat(getLocale(), { numeric: "auto", style: "short" });
  if (minutes < 60) return format.format(-minutes, "minute");
  const hours = Math.round(minutes / 60);
  return hours < 24 ? format.format(-hours, "hour") : format.format(-Math.round(hours / 24), "day");
}

// Réglages › À propos, sur le modèle de Listo : version (le commit de l'image), état de la mise à jour,
// liens vers l'auteur et le projet, licence et crédits.
export async function aboutView({ profile }) {
  const about = await getAbout();
  const unread = changelogNews(profile.changelog).badge;
  const state = h("span", { class: "about-update", "aria-live": "polite" });

  function showUpdate(update, checking = false) {
    const words = {
      up_to_date: ["about-update__ok", t("about.update.up_to_date")],
      available: ["about-update__new", t("about.update.available")],
      unknown: ["muted", t("about.update.unknown")],
      disabled: ["muted", t("about.update.disabled")],
      dev: ["muted", t("about.update.dev")],
    };
    const [tone, text] = checking ? ["muted", t("about.update.checking")] : words[update.status] ?? words.unknown;
    // Le point de Réglages suit la réponse (installée depuis : il disparaît).
    if (!checking) window.dispatchEvent(new CustomEvent("popote:update", { detail: { status: update.status } }));
    const label =
      update.status === "available" && update.compare_url && !checking
        ? h("a", { class: tone, href: update.compare_url, ...outside }, text)
        : h("span", { class: tone }, text);
    const canCheck = !["disabled", "dev"].includes(update.status);
    replaceChildren(
      state,
      label,
      update.checked_at && !checking && h("span", { class: "muted" }, ` · ${since(update.checked_at)}`),
      canCheck &&
        h(
          "button",
          {
            type: "button",
            class: "icon-btn icon-btn--flat",
            "aria-label": t("about.update.check"),
            disabled: checking,
            onClick: async () => {
              showUpdate(update, true);
              try {
                showUpdate(await checkUpdate());
              } catch {
                showUpdate({ status: "unknown" });
              }
            },
          },
          icon("reset"),
        ),
    );
  }

  showUpdate({ status: "unknown" }, true);
  getUpdate().then(showUpdate, () => showUpdate({ status: "unknown" }));

  const version = about.commit_url ? h("a", { href: about.commit_url, ...outside }, about.version) : h("span", {}, about.version);
  return [
    settingsHead(t("about.title")),
    h(
      "div",
      { class: "stack stack--lg" },
      h(
        "div",
        { class: "group" },
        h("div", { class: "row about-version" }, h("span", { class: "row__main row__title" }, t("about.version.prefix"), version), state),
        linkRow("#/reglages/apropos/nouveautes", "sparkle", t("changelog.title"), t(unread ? "changelog.unread" : "changelog.hint"), unread && newDot()),
        h(
          "div",
          { class: "row about-links" },
          h("a", { href: about.author_url, ...outside }, icon("pencil", "icon--sm"), h("span", {}, about.author)),
          h("a", { href: about.project_url, ...outside }, icon("link", "icon--sm"), h("span", {}, t("about.project"))),
        ),
        h("div", { class: "row" }, h("span", { class: "row__main row__title" }, t("about.license")), h("span", { class: "muted" }, about.license)),
        h(
          "div",
          { class: "row" },
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("about.scan")), h("span", { class: "muted small" }, t("about.scan.data"))),
        ),
        h(
          "div",
          { class: "row" },
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("about.nutrition")), h("span", { class: "muted small" }, t("about.nutrition.data"))),
        ),
        h(
          "div",
          { class: "row" },
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("about.seasons")), h("span", { class: "muted small" }, t("about.seasons.data"))),
        ),
      ),
      h(
        "div",
        { class: "group" },
        h(
          "button",
          { type: "button", class: "row row--link row--button", onClick: clearAppCache },
          h("span", { class: "module-icon module-icon--on" }, icon("reset")),
          h("span", { class: "row__main" }, h("span", { class: "row__title" }, t("about.cache.clear")), h("span", { class: "muted small" }, t("about.cache.hint"))),
        ),
      ),
      h("p", { class: "muted small section-help" }, t("about.text")),
    ),
  ];
}

// Vider le cache : caches du service worker effacés et service worker retiré, puis rechargement ;
// tout est repris au serveur. Les réglages et les modifications en attente (stockage local) restent.
async function clearAppCache() {
  const ok = await confirmAction({ title: t("about.cache.confirm.title"), text: t("about.cache.confirm.text"), confirm: t("about.cache.confirm") });
  if (!ok) return;
  try {
    if ("caches" in window) {
      const keys = await caches.keys();
      await Promise.all(keys.filter((key) => key.startsWith("popote-")).map((key) => caches.delete(key)));
    }
    const registrations = (await navigator.serviceWorker?.getRegistrations()) ?? [];
    await Promise.all(registrations.map((registration) => registration.unregister()));
  } finally {
    location.reload();
  }
}
