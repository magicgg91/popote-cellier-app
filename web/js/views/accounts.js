// Réglages › Administration (administrateurs) : comptes, demandes, création, fiche d'un compte,
// export de la famille.
import {
  adminAccept, adminAccounts, adminChange, adminCreate, adminDelete, adminDisableTotp, adminGrantModule, adminRefuse, adminResetPassword, adminUnlinkOidc,
  ApiError, getPreparations, getSecrets, saveOidcSecret,
} from "../api.js";
import { authError, field, submitter } from "../auth-ui.js";
import { MODULE_ICONS, segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { confirmAction, sheet } from "../recipe-ui.js";
import { fold } from "./connections.js";
import { auditFold, browserNameFold, localHostsFold } from "./admin-security.js";
import { translationFold } from "./admin-translation.js";
import { preparationsRow } from "./preparations.js";
import { adminLinksSection } from "./public-links.js";
import { restoreRow } from "./restore.js";
import { exportRow, section, settingsHead as head } from "./settings.js";

function statusBox() {
  return h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
}

function badges(account, oidc) {
  return h(
    "span",
    { class: "chips" },
    account.is_admin && h("span", { class: "badge" }, t("accounts.badge.admin")),
    !account.active && h("span", { class: "badge badge--warn" }, t("accounts.badge.disabled")),
    account.must_change_password && h("span", { class: "badge" }, t("accounts.badge.temporary")),
    oidc && account.oidc_only && h("span", { class: "badge" }, t("accounts.badge.oidc_only", { name: oidc.name })),
    oidc && !account.oidc_only && account.oidc_linked && h("span", { class: "badge" }, t("accounts.badge.oidc_linked", { name: oidc.name })),
    account.totp && h("span", { class: "badge badge--success" }, t("accounts.badge.totp")),
  );
}

// Mot de passe provisoire : montré une seule fois, à transmettre à la personne.
function temporaryCard(username, password) {
  return h(
    "div",
    { class: "notice stack stack--sm", role: "status" },
    h("p", { class: "row__title" }, t("accounts.temporary.title", { username })),
    h("p", { class: "secret-text" }, password),
    h("p", { class: "muted small" }, t("accounts.temporary.help")),
  );
}

function requestCard(request, refresh, toast) {
  const status = statusBox();
  const username = field(`req-user-${request.id}`, t("auth.username"), { value: request.username, autocapitalize: "none", spellcheck: "false", maxlength: "50" });
  const name = field(`req-name-${request.id}`, t("auth.name"), { value: request.name, maxlength: "80" });
  const accept = h("button", { type: "submit", class: "btn btn--primary btn--compact" }, t("accounts.request.accept"));
  const refuse = h("button", {
    type: "button",
    class: "btn btn--danger-outline btn--compact",
    onClick: async () => {
      const ok = await confirmAction({ title: t("accounts.request.refuse.title"), text: t("accounts.request.refuse.text"), confirm: t("accounts.request.refuse"), danger: true });
      if (!ok) return;
      try {
        refresh(await adminRefuse(request.id));
      } catch (error) {
        toast(authError(error));
      }
    },
  }, t("accounts.request.refuse"));
  const form = h("form", { class: "card stack stack--sm", novalidate: true }, status, username.node, name.node, h("div", { class: "row-actions" }, accept, refuse));
  submitter(form, status, accept, async () => {
    refresh(await adminAccept(request.id, { username: username.input.value.trim(), name: name.input.value.trim() }));
    toast(t("accounts.request.accepted"));
  });
  return form;
}

// Administration, en deux onglets comme dans Listo : les comptes de la famille, et les réglages
// qui valent pour toute l'installation (modèle de la maison, export de la famille). L'onglet est
// dans l'adresse (?onglet=reglages) : retour et liens y ramènent.
export const ADMIN_SETTINGS = "#/reglages/comptes?onglet=reglages";

// Administration › Réglages › Connexion avec le fournisseur OIDC : le secret du client, gardé
// chiffré en base. Le serveur ne le renvoie jamais : seulement ses quatre derniers caractères.
function oidcFold(initial, toast) {
  const box = fold("a-oidc", "shield", t("admin.oidc.title", { name: initial.name }));
  let oidc = initial;
  const problem = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

  async function save(value, message) {
    replaceChildren(problem);
    try {
      oidc = (await saveOidcSecret(value)).oidc;
      toast(message);
      draw();
    } catch (error) {
      const code = error instanceof ApiError && error.detail?.code;
      replaceChildren(problem, h("p", {}, t(code === "oidc_secret_invalid" || code === "oidc_secret_required" ? `admin.oidc.error.${code}` : "error.server")));
      problem.focus();
    }
  }

  function draw() {
    const input = h("input", { class: "field secret-text", id: "oidc-secret", type: "password", autocomplete: "off", spellcheck: "false", maxlength: "500", placeholder: t("admin.oidc.placeholder") });
    const submit = h("button", { type: "submit", class: "btn btn--primary btn--fit" }, t(oidc.secret_set ? "admin.oidc.replace" : "common.save"));
    const form = h("form", { class: "stack stack--sm", novalidate: true },
      h("label", { class: "label", for: "oidc-secret" }, t(oidc.secret_set ? "admin.oidc.new" : "admin.oidc.secret")), input, h("div", {}, submit));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!input.value.trim()) return input.focus();
      submit.disabled = true;
      await save(input.value.trim(), t("admin.oidc.saved"));
      submit.disabled = false;
    });
    box.state.textContent = oidc.secret_set ? t("admin.oidc.state.on", { hint: oidc.secret_hint }) : t("admin.oidc.state.off");
    box.element.querySelector(".module-icon").classList.toggle("module-icon--on", oidc.secret_set);
    replaceChildren(
      box.body,
      h("div", { class: "stack stack--xs" },
        h("p", { class: "small" }, h("span", { class: "muted" }, t("admin.oidc.issuer")), h("br", {}), h("span", { class: "pre-line" }, oidc.issuer)),
        h("p", { class: "small" }, h("span", { class: "muted" }, t("admin.oidc.client")), h("br", {}), oidc.client_id),
        h("p", { class: "muted small" }, t("admin.oidc.from_env"))),
      oidc.secret_set
        ? h("p", { class: "notice notice--success", role: "status" }, icon("lock"), h("span", {}, oidc.secret_hint ? t("admin.oidc.saved.hint", { hint: oidc.secret_hint }) : t("admin.oidc.saved")))
        : h("p", { class: "notice notice--warn", role: "status" }, icon("info"), h("span", {}, t("admin.oidc.missing", { name: oidc.name }))),
      problem,
      form,
      oidc.secret_set && h("div", { class: "row-actions row-actions--wrap" },
        h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--fit", onClick: async () => {
          const ok = await confirmAction({ title: t("admin.oidc.remove.title"), text: t("admin.oidc.remove.text", { name: oidc.name }), confirm: t("admin.oidc.remove"), danger: true });
          if (ok) await save("", t("admin.oidc.removed"));
        } }, t("admin.oidc.remove"))),
      h("p", { class: "muted small" }, t("admin.oidc.sealed")),
    );
  }
  draw();
  return box.element;
}

function adminTabs(current) {
  const tab = (id, href) =>
    h("a", { class: "tabs__tab", href, "aria-current": current === id ? "page" : null, "data-focus-key": `tab:${id}` }, t(`admin.tab.${id}`));
  return h("nav", { class: "tabs", "aria-label": t("admin.title") }, tab("accounts", "#/reglages/comptes"), tab("settings", ADMIN_SETTINGS));
}

export async function accountsView({ profile, query, toast }) {
  const current = query?.get("onglet") === "reglages" ? "settings" : "accounts";
  const box = h("div", { class: "stack stack--lg" });
  if (current === "settings") {
    // Le modèle de la maison se règle dans Connexions › Lecture par IA : ici, un lien.
    const reading = profile.modules.some((module) => ["cellar", "recipes"].includes(module.id) && module.available);
    const house = reading && h("a", { class: "row row--link", href: "#/reglages/connexions?modele" },
      h("span", { class: "module-icon module-icon--on" }, icon("camera")),
      h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("house.title")), h("span", { class: "muted small" }, t("house.moved"))),
      icon("chev-r", "muted"));
    const [secrets, preparations, links, localHosts, browserName, translating] = await Promise.all([
      getSecrets(), getPreparations().catch(() => ({ count: 0 })), adminLinksSection({ toast }).catch(() => null),
      localHostsFold({ toast }).catch(() => null), browserNameFold({ toast }).catch(() => null),
      // Traduction du contenu : avec les recettes ou la cave.
      reading ? translationFold({ toast }).catch(() => null) : null,
    ]);
    replaceChildren(
      box,
      secrets.master_key === "file" &&
        h("p", { class: "notice notice--warn", role: "status" }, icon("lock"), h("span", {}, t("admin.key.file"), " ", h("a", { href: "#/aide/reglages" }, t("admin.key.how")))),
      secrets.oidc.enabled && section("acc-login", t("admin.login"), h("div", { class: "group" }, oidcFold(secrets.oidc, toast))),
      house && section("acc-shared", t("admin.shared"), h("div", { class: "group" }, house)),
      translating && section("acc-translation", t("admin.translation.title"), h("div", { class: "group" }, translating)),
      links,
      section("acc-security", t("admin.security"), h("div", { class: "group" }, auditFold(), localHosts, browserName)),
      section(
        "acc-data",
        t("admin.data"),
        h("div", { class: "group" }, preparationsRow(preparations.count), exportRow("/api/export?scope=family", t("settings.export.family"), t("settings.export.family.hint")), restoreRow()),
      ),
    );
    return [head(t("admin.title")), adminTabs(current), box];
  }
  const render = (data) => {
    replaceChildren(
      box,
      data.requests.length > 0 &&
        h(
          "section",
          { class: "stack stack--sm", "aria-labelledby": "acc-requests" },
          h("h2", { class: "section-title", id: "acc-requests" }, t("accounts.requests", { count: data.requests.length })),
          data.requests.map((request) => requestCard(request, render, toast)),
        ),
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "acc-list" },
        // L'onglet « Comptes » dit déjà ce qu'est la liste : le titre reste pour les lecteurs d'écran.
        h("h2", { class: data.requests.length > 0 ? "section-title" : "visually-hidden", id: "acc-list" }, t("accounts.list")),
        h(
          "div",
          { class: "group" },
          data.accounts.map((account) =>
            h(
              "a",
              { class: account.active ? "row row--link" : "row row--link row--off", href: `#/reglages/comptes/${account.id}` },
              h("span", { class: "avatar", "aria-hidden": "true" }, (account.name || "?").charAt(0).toUpperCase()),
              h(
                "span",
                { class: "row__main stack stack--xs" },
                h("span", { class: "row__title" }, account.name, " ", h("span", { class: "muted small" }, `@${account.username}`)),
                badges(account, data.oidc),
              ),
              icon("chev-r", "muted"),
            ),
          ),
        ),
      ),
      h("a", { class: "btn btn--primary btn--block", href: "#/reglages/comptes/nouveau" }, icon("plus"), t("accounts.add")),
    );
  };
  render(await adminAccounts());
  return [head(t("admin.title")), adminTabs(current), box];
}

export async function accountNewView({ toast }) {
  const { oidc, local_login: localLogin } = await adminAccounts();
  const status = statusBox();
  const result = h("div", { class: "stack" });
  const username = field("new-user", t("auth.username"), { autocapitalize: "none", spellcheck: "false", required: true, maxlength: "50" }, t("auth.username.rule"));
  const name = field("new-name", t("auth.name"), { maxlength: "80" }, t("auth.name.hint"));
  const admin = h("input", { type: "checkbox", id: "new-admin" });
  const modes = oidc && localLogin
    ? [
        { id: "password", label: t("accounts.mode.password", { name: oidc.name }) },
        { id: "oidc", label: t("accounts.mode.oidc", { name: oidc.name }) },
      ]
    : [];
  const modeInputs = modes.map((mode, index) => h("input", { type: "radio", name: "new-mode", value: mode.id, checked: index === 0 }));
  const button = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t("accounts.create"));
  const form = h(
    "form",
    { class: "card stack", novalidate: true },
    status,
    username.node,
    name.node,
    h("label", { class: "option", for: "new-admin" }, admin, t("accounts.admin")),
    modes.length > 0 &&
      h(
        "fieldset",
        { class: "fieldset stack stack--sm" },
        h("legend", { class: "label" }, t("accounts.mode")),
        modes.map((mode, index) => h("label", { class: "option" }, modeInputs[index], mode.label)),
      ),
    h("p", { class: "muted small" }, !localLogin ? t("accounts.create.oidc_help", { name: oidc?.name ?? "" }) : t("accounts.create.help")),
    button,
  );
  submitter(form, status, button, async () => {
    const oidcOnly = modeInputs.some((input) => input.checked && input.value === "oidc");
    const created = await adminCreate({ username: username.input.value.trim(), name: name.input.value.trim(), is_admin: admin.checked, oidc_only: oidcOnly });
    form.reset();
    toast(t("accounts.created"));
    replaceChildren(
      result,
      created.temporary_password && temporaryCard(created.account.username, created.temporary_password),
      h("a", { class: "btn btn--secondary btn--block", href: "#/reglages/comptes" }, t("accounts.back")),
    );
  });
  return [head(t("accounts.add"), "#/reglages/comptes"), h("div", { class: "stack stack--lg" }, result, form)];
}

// Suppression définitive d'un compte : ce qui part, ce qui reste, et l'identifiant à recopier.
function deleteSheet(account, toast) {
  const status = statusBox();
  const confirm = field("acc-delete", t("accounts.delete.confirm", { username: account.username }), { autocomplete: "off", autocapitalize: "none", spellcheck: "false" });
  const submit = h("button", { type: "submit", class: "btn btn--danger", disabled: true }, t("accounts.delete"));
  confirm.input.addEventListener("input", () => {
    submit.disabled = confirm.input.value.trim().toLowerCase() !== account.username;
  });
  const form = h(
    "form",
    { class: "stack", novalidate: true },
    h("p", {}, t("accounts.delete.text", { name: account.name })),
    h("ul", { class: "bullets muted" }, ["gone", "households", "kept"].map((key) => h("li", {}, t(`accounts.delete.${key}`)))),
    h("p", { class: "muted small" }, t("accounts.delete.export")),
    status,
    confirm.node,
    h("div", { class: "sheet__actions" },
      h("button", { type: "button", class: "btn btn--secondary", onClick: () => dialog.close() }, t("common.cancel")),
      submit),
  );
  const dialog = sheet(t("accounts.delete.title", { name: account.name }), form);
  submitter(form, status, submit, async () => {
    await adminDelete(account.id, confirm.input.value);
    dialog.close();
    toast(t("accounts.deleted", { name: account.name }));
    location.hash = "#/reglages/comptes";
  });
}

export async function accountView({ params, profile, toast }) {
  const id = Number(params[0]);
  const box = h("div", { class: "stack stack--lg" });
  const notice = h("div", { class: "stack" });

  async function act(action, confirm) {
    if (confirm && !(await confirmAction(confirm))) return;
    try {
      const data = await action();
      if (data.temporary_password) {
        const account = data.accounts.find((a) => a.id === id);
        replaceChildren(notice, temporaryCard(account.username, data.temporary_password));
      }
      render(data);
    } catch (error) {
      toast(authError(error));
    }
  }

  const render = (data) => {
    const account = data.accounts.find((a) => a.id === id);
    if (!account) {
      replaceChildren(box, h("p", { class: "card empty" }, t("error.notfound")));
      return;
    }
    const { oidc } = data;
    const self = account.id === profile.user.id;
    const status = statusBox();
    const name = field("acc-name", t("auth.name"), { value: account.name, maxlength: "80" });
    const save = h("button", { type: "submit", class: "btn btn--secondary btn--compact align-start" }, t("common.save"));
    const nameForm = h("form", { class: "stack stack--sm", novalidate: true }, status, name.node, save);
    submitter(nameForm, status, save, async () => {
      render(await adminChange(id, { name: name.input.value.trim() }));
      toast(t("accounts.saved"));
    });
    const button = (label, onClick, danger = false) =>
      h("button", { type: "button", class: danger ? "btn btn--danger-outline" : "btn btn--secondary", onClick }, label);
    const roleChoice = segmentedChoice(
      t("accounts.role"),
      [
        { id: "user", content: t("accounts.role.user") },
        { id: "admin", content: t("accounts.role.admin") },
      ],
      account.is_admin ? "admin" : "user",
      (role) => act(() => adminChange(id, { is_admin: role === "admin" })),
    );
    const modules = Object.entries(account.modules ?? {});

    replaceChildren(
      box,
      notice,
      h(
        "div",
        { class: "card stack" },
        h("p", { class: "row__title" }, `@${account.username}`, " ", badges(account, oidc)),
        nameForm,
      ),
      section("acc-role", t("accounts.role"), h("div", { class: "card" }, roleChoice)),
      modules.length > 0 &&
        section(
          "acc-modules",
          t("accounts.modules"),
          account.is_admin
            ? h("p", { class: "card muted" }, t("accounts.modules.admin"))
            : h(
                "div",
                { class: "group" },
                modules.map(([module, allowed]) =>
                  h(
                    "div",
                    { class: "row" },
                    h("span", { class: allowed ? "module-icon module-icon--on" : "module-icon" }, icon(MODULE_ICONS[module])),
                    h("span", { class: "row__main row__title" }, t(`module.${module}`)),
                    h("button", {
                      type: "button",
                      role: "switch",
                      class: "switch",
                      "aria-checked": String(allowed),
                      "aria-label": t(`module.${module}`),
                      onClick: () => act(() => adminGrantModule(id, module, !allowed)),
                    }),
                  ),
                ),
              ),
          !account.is_admin && "assistants" in account.modules && h("p", { class: "muted small section-help" }, t("accounts.assistants.help")),
        ),
      oidc && data.local_login &&
        section(
          "acc-login",
          t("accounts.mode"),
          h(
            "div",
            { class: "card" },
            segmentedChoice(
              t("accounts.mode"),
              [
                { id: "password", content: t("accounts.mode.password", { name: oidc.name }) },
                { id: "oidc", content: t("accounts.mode.oidc", { name: oidc.name }) },
              ],
              account.oidc_only ? "oidc" : "password",
              (mode) =>
                act(
                  () => adminChange(id, { oidc_only: mode === "oidc" }),
                  mode === "oidc" ? { title: t("accounts.oidc_only.title", { name: oidc.name }), text: t("accounts.oidc_only.text", { name: oidc.name }), confirm: t("common.confirm") } : null,
                ),
            ),
          ),
        ),
      section(
        "acc-security",
        t("settings.security"),
        h(
          "div",
          { class: "stack stack--sm" },
          data.local_login && !account.oidc_only &&
            button(t("accounts.reset"), () => act(() => adminResetPassword(id), { title: t("accounts.reset.title"), text: t("accounts.reset.text"), confirm: t("accounts.reset") })),
          account.totp &&
            button(t("accounts.totp_off"), () => act(() => adminDisableTotp(id), { title: t("accounts.totp_off.title"), text: t("accounts.totp_off.text"), confirm: t("accounts.totp_off"), danger: true }), true),
          oidc && account.oidc_linked &&
            button(t("accounts.unlink", { name: oidc.name }), () => act(() => adminUnlinkOidc(id), { title: t("accounts.unlink.title", { name: oidc.name }), text: t("accounts.unlink.text", { name: oidc.name }), confirm: t("accounts.unlink", { name: oidc.name }), danger: true }), true),
          !self &&
            (account.active
              ? button(t("accounts.disable"), () => act(() => adminChange(id, { active: false }), { title: t("accounts.disable.title"), text: t("accounts.disable.text"), confirm: t("accounts.disable"), danger: true }), true)
              : button(t("accounts.enable"), () => act(() => adminChange(id, { active: true })))),
          !self && button(t("accounts.delete"), () => deleteSheet(account, toast), true),
        ),
      ),
    );
  };
  render(await adminAccounts());
  return [head(t("accounts.account"), "#/reglages/comptes"), box];
}
