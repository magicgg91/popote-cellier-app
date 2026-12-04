// Réglages › Comptes (administrateurs) : liste, demandes de compte, création, fiche d'un compte.
import {
  adminAccept, adminAccounts, adminChange, adminCreate, adminDisableTotp, adminRefuse, adminResetPassword, adminUnlinkOidc,
} from "../api.js";
import { authError, field, submitter } from "../auth-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { confirmAction } from "../recipe-ui.js";

function head(title, back = "#/reglages") {
  return h(
    "header",
    { class: "page-head" },
    h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, t("settings.title")), h("h1", { class: "title" }, title)),
  );
}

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

export async function accountsView({ toast }) {
  const box = h("div", { class: "stack stack--lg" });
  const render = (data) => {
    replaceChildren(
      box,
      data.requests.length > 0 &&
        h(
          "section",
          { class: "stack stack--sm", "aria-labelledby": "acc-requests" },
          h("h2", { class: "section-title", id: "acc-requests" }, t("accounts.requests", { count: data.requests.length })),
          h("p", { class: "muted small" }, t("accounts.requests.help", { name: data.oidc?.name ?? "" })),
          data.requests.map((request) => requestCard(request, render, toast)),
        ),
      h(
        "section",
        { class: "stack stack--sm", "aria-labelledby": "acc-list" },
        h("h2", { class: "section-title", id: "acc-list" }, t("accounts.list")),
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
  return [head(t("accounts.title")), box];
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
    const toggle = (label, checked, onChange, disabled = false) =>
      h(
        "div",
        { class: "row" },
        h("p", { class: "row__main row__title" }, label),
        h("button", { type: "button", role: "switch", class: "switch", "aria-checked": String(checked), "aria-label": label, disabled, onClick: () => onChange(!checked) }),
      );

    replaceChildren(
      box,
      notice,
      h(
        "div",
        { class: "card stack" },
        h("p", { class: "row__title" }, `@${account.username}`, " ", badges(account, oidc)),
        nameForm,
      ),
      h(
        "div",
        { class: "group" },
        toggle(t("accounts.admin"), account.is_admin, (value) => act(() => adminChange(id, { is_admin: value }))),
        toggle(
          t("accounts.active"),
          account.active,
          (value) => act(() => adminChange(id, { active: value }), value ? null : { title: t("accounts.disable.title"), text: t("accounts.disable.text"), confirm: t("accounts.disable"), danger: true }),
          self,
        ),
        oidc && data.local_login &&
          toggle(t("accounts.mode.oidc", { name: oidc.name }), account.oidc_only, (value) =>
            act(() => adminChange(id, { oidc_only: value }), value ? { title: t("accounts.oidc_only.title", { name: oidc.name }), text: t("accounts.oidc_only.text", { name: oidc.name }), confirm: t("common.confirm") } : null),
          ),
      ),
      h(
        "div",
        { class: "stack stack--sm" },
        data.local_login && !account.oidc_only &&
          h("button", {
            type: "button",
            class: "btn btn--secondary",
            onClick: () => act(() => adminResetPassword(id), { title: t("accounts.reset.title"), text: t("accounts.reset.text"), confirm: t("accounts.reset") }),
          }, t("accounts.reset")),
        account.totp &&
          h("button", {
            type: "button",
            class: "btn btn--danger-outline",
            onClick: () => act(() => adminDisableTotp(id), { title: t("accounts.totp_off.title"), text: t("accounts.totp_off.text"), confirm: t("accounts.totp_off"), danger: true }),
          }, t("accounts.totp_off")),
        oidc && account.oidc_linked &&
          h("button", {
            type: "button",
            class: "btn btn--danger-outline",
            onClick: () => act(() => adminUnlinkOidc(id), { title: t("accounts.unlink.title", { name: oidc.name }), text: t("accounts.unlink.text", { name: oidc.name }), confirm: t("accounts.unlink", { name: oidc.name }), danger: true }),
          }, t("accounts.unlink", { name: oidc.name })),
      ),
    );
  };
  render(await adminAccounts());
  return [head(t("accounts.account"), "#/reglages/comptes"), box];
}
