import { h, icon } from "../dom.js";
import { t } from "../i18n.js";
import { accentPicker, moduleSwitch, MODULE_ICONS, themePicker } from "../components.js";

function linkRow(href, iconName, title, hint) {
  return h(
    "a",
    { class: "row row--link", href },
    h("span", { class: "module-icon module-icon--on" }, icon(iconName)),
    h("span", { class: "row__main" }, h("span", { class: "row__title" }, title), h("span", { class: "muted small" }, hint)),
    icon("chev-r", "muted"),
  );
}

// Téléchargement direct de l'archive : le navigateur l'enregistre sous le nom donné par le serveur.
function exportRow(href, title, hint) {
  return h(
    "a",
    { class: "row row--link", href, download: "" },
    h("span", { class: "module-icon module-icon--on" }, icon("export")),
    h("span", { class: "row__main" }, h("span", { class: "row__title" }, title), h("span", { class: "muted small" }, hint)),
  );
}

export function settingsView({ profile, changeSettings, changeModule, signOut }) {
  const { user, settings, modules } = profile;
  const initial = (user.name || "?").trim().charAt(0).toUpperCase();
  return [
    h("header", { class: "page-head" }, h("h1", { class: "display page-head__text" }, t("settings.title"))),
    h(
      "div",
      { class: "stack stack--lg" },
      h(
        "section",
        { "aria-labelledby": "s-account" },
        h("h2", { class: "section-title", id: "s-account" }, t("settings.account")),
        h(
          "div",
          { class: "group" },
          h(
            "div",
            { class: "row" },
            h("span", { class: "avatar", "aria-hidden": "true" }, initial),
            h(
              "div",
              { class: "row__main" },
              h("p", { class: "row__title" }, user.name),
              h("p", { class: "muted small" }, `@${user.username} · `, user.is_admin ? t("settings.role.admin") : t("settings.role.user")),
            ),
          ),
          linkRow("#/reglages/securite", "lock", t("security.title"), t("security.hint")),
          linkRow("#/reglages/foyers", "home", t("households.title"), t("households.hint")),
          linkRow("#/reglages/listo", "send", t("listo.title"), t(profile.listo?.status === "connected" ? "listo.hint.connected" : "listo.hint")),
          user.is_admin && linkRow("#/reglages/comptes", "users", t("accounts.title"), t("accounts.hint")),
        ),
      ),
      h(
        "section",
        { "aria-labelledby": "s-appearance" },
        h("h2", { class: "section-title", id: "s-appearance" }, t("settings.appearance")),
        h(
          "div",
          { class: "card stack" },
          h("div", { class: "stack stack--sm" }, h("p", { class: "row__title" }, t("settings.theme")), themePicker(settings.theme, (theme) => changeSettings({ theme }))),
          h(
            "div",
            { class: "stack" },
            h("p", { class: "row__title" }, t("settings.accent"), " ", h("span", { class: "muted small" }, t("settings.accent.personal"))),
            accentPicker(settings.accent, (accent) => changeSettings({ accent })),
          ),
        ),
      ),
      h(
        "section",
        { "aria-labelledby": "s-home" },
        h("h2", { class: "section-title", id: "s-home" }, t("settings.home")),
        h(
          "div",
          { class: "group" },
          h(
            "a",
            { class: "row row--link", href: "#/reglages/accueil" },
            h("span", { class: "module-icon module-icon--on" }, icon("home")),
            h("span", { class: "row__main" }, h("span", { class: "row__title" }, t("home.edit")), h("span", { class: "muted small" }, t("home.edit.hint"))),
            icon("chev-r", "muted"),
          ),
        ),
      ),
      h(
        "section",
        { "aria-labelledby": "s-modules" },
        h("h2", { class: "section-title", id: "s-modules" }, t("settings.modules")),
        h(
          "div",
          { class: "group" },
          modules.map((module) =>
            h(
              "div",
              { class: module.available ? "row" : "row row--off" },
              h("span", { class: module.enabled ? "module-icon module-icon--on" : "module-icon" }, icon(MODULE_ICONS[module.id])),
              h("p", { class: "row__main row__title" }, t(`module.${module.id}`)),
              moduleSwitch(module, changeModule),
            ),
          ),
        ),
        h("p", { class: "muted small", style: "margin: 8px 4px 0" }, t("settings.modules.help")),
      ),
      h(
        "section",
        { "aria-labelledby": "s-data" },
        h("h2", { class: "section-title", id: "s-data" }, t("settings.data")),
        h(
          "div",
          { class: "group" },
          exportRow("/api/export", t("settings.export"), t("settings.export.hint")),
          user.is_admin && exportRow("/api/export?scope=family", t("settings.export.family"), t("settings.export.family.hint")),
        ),
        h("p", { class: "muted small", style: "margin: 8px 4px 0" }, t("settings.export.help")),
      ),
      h(
        "section",
        { "aria-labelledby": "s-help" },
        h("h2", { class: "section-title", id: "s-help" }, t("help.title")),
        h("div", { class: "group" }, linkRow("#/aide", "help", t("help.guide"), t("help.guide.hint"))),
      ),
      h("button", { type: "button", class: "btn btn--danger-outline btn--block btn--lg", onClick: signOut }, icon("logout"), t("settings.logout")),
    ),
  ];
}
