// Réglages › Connexion et sécurité : mot de passe, double authentification, fournisseur OIDC.
import { changePassword, getAccount, totpDisable, totpEnable, totpRecovery, totpSetup } from "../api.js";
import { field, passwordProps, recoveryCodes, submitter } from "../auth-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";

function head() {
  return h(
    "header",
    { class: "page-head" },
    h("a", { class: "icon-btn icon-btn--flat", href: "#/reglages", "aria-label": t("settings.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, t("settings.title")), h("h1", { class: "title" }, t("security.title"))),
  );
}

function section(id, title, ...content) {
  return h("section", { class: "stack stack--sm", "aria-labelledby": id }, h("h2", { class: "section-title", id }, title), ...content);
}

function statusBox() {
  return h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
}

function passwordSection(toast) {
  const status = statusBox();
  const current = field("pw-current", t("security.password.current"), { type: "password", autocomplete: "current-password", required: true, maxlength: "200" });
  const next = field("pw-new", t("auth.password.new"), passwordProps("new-password"), t("auth.password.rule"));
  const confirm = field("pw-confirm", t("auth.password.confirm"), passwordProps("new-password"));
  const button = h("button", { type: "submit", class: "btn btn--primary" }, t("auth.password.save"));
  const form = h("form", { class: "card stack", novalidate: true }, status, current.node, next.node, confirm.node, button);
  submitter(form, status, button, async () => {
    if (next.input.value !== confirm.input.value) throw { code: "mismatch" };
    await changePassword(current.input.value, next.input.value);
    form.reset();
    toast(t("security.password.changed"));
  });
  return section("sec-password", t("security.password"), form, h("p", { class: "muted small" }, t("security.password.help")));
}

// Petit formulaire « code puis action » (désactiver, nouveaux codes de secours).
function codeForm(id, label, action, danger = false) {
  const status = statusBox();
  const code = field(id, t("security.totp.code"), { autocomplete: "one-time-code", autocapitalize: "none", spellcheck: "false", required: true, maxlength: "20" });
  const button = h("button", { type: "submit", class: danger ? "btn btn--danger" : "btn btn--primary" }, label);
  const form = h("form", { class: "stack stack--sm", novalidate: true }, status, code.node, button);
  submitter(form, status, button, () => action(code.input.value.trim()));
  return form;
}

function totpSection(account, box, render, toast) {
  if (account.totp) {
    const actions = h("div", { class: "stack" });
    const choose = (kind) => {
      replaceChildren(
        actions,
        kind === "disable"
          ? codeForm("totp-off", t("security.totp.disable"), async (code) => render(await totpDisable(code)), true)
          : codeForm("totp-new", t("security.recovery.renew"), async (code) => {
              const result = await totpRecovery(code);
              render(result.account, result.recovery_codes);
            }),
        h("button", { type: "button", class: "btn btn--ghost", onClick: () => replaceChildren(actions, buttons) }, t("common.cancel")),
      );
    };
    const buttons = h(
      "div",
      { class: "row-actions row-actions--wrap" },
      h("button", { type: "button", class: "btn btn--secondary btn--compact", onClick: () => choose("renew") }, t("security.recovery.renew")),
      h("button", { type: "button", class: "btn btn--danger-outline btn--compact", onClick: () => choose("disable") }, t("security.totp.disable")),
    );
    actions.append(buttons);
    return h(
      "div",
      { class: "card stack" },
      h("p", { class: "row__title" }, h("span", { class: "badge badge--success" }, t("security.totp.on")), " ", t("security.recovery.left", { count: account.recovery_left })),
      h("p", { class: "muted small" }, t("security.totp.on.help")),
      actions,
    );
  }
  const start = h("button", {
    type: "button",
    class: "btn btn--primary",
    onClick: async () => {
      start.disabled = true;
      try {
        replaceChildren(box, enrolment(await totpSetup(), render));
      } catch {
        start.disabled = false;
        toast(t("error.server"));
      }
    },
  }, t("security.totp.enable"));
  return h("div", { class: "card stack" }, h("p", { class: "muted" }, t("security.totp.off.help")), start);
}

// Activation : QR code (ou secret à recopier, ou lien sur le téléphone), puis un premier code.
function enrolment(setup, render) {
  const status = statusBox();
  const code = field("totp-first", t("security.totp.code"), { inputmode: "numeric", autocomplete: "one-time-code", required: true, maxlength: "7" });
  const button = h("button", { type: "submit", class: "btn btn--primary" }, t("security.totp.confirm"));
  const form = h("form", { class: "stack stack--sm", novalidate: true }, status, code.node, button);
  submitter(form, status, button, async () => {
    const result = await totpEnable(code.input.value.trim());
    render(result.account, result.recovery_codes);
  });
  const qr = h("img", {
    class: "qr",
    src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(setup.qr_svg)}`,
    alt: t("security.totp.qr"),
    width: "232",
    height: "232",
  });
  return h(
    "div",
    { class: "card stack" },
    h("p", {}, t("security.totp.scan")),
    qr,
    h("a", { class: "btn btn--secondary", href: setup.uri }, t("security.totp.open")),
    h("p", { class: "muted small" }, t("security.totp.manual")),
    h("p", { class: "secret-text" }, setup.secret.match(/.{1,4}/g).join(" ")),
    form,
  );
}

export async function securityView({ toast }) {
  const box = h("div", { class: "stack stack--lg" });
  const totpBox = h("div", { class: "stack" });
  const render = (account, codes = null) => {
    replaceChildren(totpBox, codes && recoveryCodes(codes, toast), totpSection(account, totpBox, render, toast));
    replaceChildren(
      box,
      account.oidc &&
        section(
          "sec-oidc",
          t("security.oidc", { name: account.oidc.name }),
          h(
            "div",
            { class: "card stack stack--sm" },
            h("p", {}, account.method === "oidc" ? t("security.oidc.current", { name: account.oidc.name }) : account.oidc_linked ? t("security.oidc.linked", { name: account.oidc.name }) : t("security.oidc.unlinked", { name: account.oidc.name })),
            !account.oidc_linked && h("a", { class: "btn btn--secondary align-start", href: "/auth/oidc" }, t("auth.oidc.button", { name: account.oidc.name })),
          ),
        ),
      account.password ? passwordSection(toast) : section("sec-password", t("security.password"), h("p", { class: "card muted" }, t("security.password.none", { name: account.oidc?.name ?? "" }))),
      section("sec-totp", t("security.totp"), totpBox),
    );
  };
  render(await getAccount());
  return [head(), h("div", { class: "stack stack--lg" }, h("p", { class: "muted small" }, t("security.intro")), box)];
}
