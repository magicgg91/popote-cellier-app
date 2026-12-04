// Connexion : premier compte admin au premier lancement, identifiant et mot de passe,
// bouton du fournisseur OIDC, code de double authentification, nouveau mot de passe.
import { authStatus, logout, passwordLogin, sendCode, sendNewPassword, setupAdmin } from "../api.js";
import { field, passwordProps, submitter } from "../auth-ui.js";
import { h, icon } from "../dom.js";
import { t } from "../i18n.js";

const OIDC_OUTCOMES = ["request", "pending", "request_refused", "refused", "disabled", "full", "error"];

function page(title, intro, ...content) {
  return [
    h(
      "div",
      { class: "auth-page stack stack--lg" },
      h(
        "div",
        { class: "stack stack--sm" },
        h("img", { class: "auth-page__logo", src: "/icons/icon.svg", alt: "", width: "56", height: "56" }),
        h("h1", { class: "display" }, title),
        intro && h("p", { class: "muted" }, intro),
      ),
      ...content,
    ),
  ];
}

function statusBox() {
  return h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
}

// Mot de passe saisi deux fois : refusé tout de suite s'ils diffèrent.
function newPasswordFields(prefix) {
  const password = field(`${prefix}-password`, t("auth.password.new"), passwordProps("new-password"), t("auth.password.rule"));
  const confirm = field(`${prefix}-confirm`, t("auth.password.confirm"), passwordProps("new-password"));
  const check = () => {
    if (password.input.value !== confirm.input.value) throw { code: "mismatch" };
    return password.input.value;
  };
  return { nodes: [password.node, confirm.node], check };
}

function setupView(signedIn) {
  const status = statusBox();
  const username = field("setup-username", t("auth.username"), { autocomplete: "username", autocapitalize: "none", spellcheck: "false", required: true, maxlength: "50" }, t("auth.username.rule"));
  const name = field("setup-name", t("auth.name"), { autocomplete: "name", maxlength: "80" }, t("auth.name.hint"));
  const passwords = newPasswordFields("setup");
  const button = h("button", { type: "submit", class: "btn btn--primary btn--block btn--lg" }, t("auth.setup.submit"));
  const form = h("form", { class: "card stack", novalidate: true }, status, username.node, name.node, ...passwords.nodes, button);
  submitter(form, status, button, async () => {
    const password = passwords.check();
    await setupAdmin({ username: username.input.value.trim(), name: name.input.value.trim(), password });
    await signedIn();
  });
  return page(t("auth.setup.title"), t("auth.setup.intro"), form, h("p", { class: "muted small" }, t("auth.setup.note")));
}

function codeView(signedIn, rerender) {
  const status = statusBox();
  const code = field("login-code", t("auth.code"), { inputmode: "text", autocomplete: "one-time-code", autocapitalize: "none", spellcheck: "false", required: true, maxlength: "20" }, t("auth.code.hint"));
  const button = h("button", { type: "submit", class: "btn btn--primary btn--block btn--lg" }, t("auth.code.submit"));
  const form = h("form", { class: "card stack", novalidate: true }, status, code.node, button);
  submitter(form, status, button, async () => {
    const { next } = await sendCode(code.input.value.trim());
    if (next) rerender();
    else await signedIn();
  });
  queueMicrotask(() => code.input.focus());
  return page(t("auth.code.title"), t("auth.code.intro"), form, h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => logout().finally(rerender) }, t("auth.cancel")));
}

function newPasswordView(signedIn) {
  const status = statusBox();
  const passwords = newPasswordFields("change");
  const button = h("button", { type: "submit", class: "btn btn--primary btn--block btn--lg" }, t("auth.password.save"));
  const form = h("form", { class: "card stack", novalidate: true }, status, ...passwords.nodes, button);
  submitter(form, status, button, async () => {
    await sendNewPassword(passwords.check());
    await signedIn();
  });
  return page(t("auth.newpassword.title"), t("auth.newpassword.intro"), form);
}

function loginForm(status, signedIn, rerender) {
  const username = field("login-username", t("auth.username"), { autocomplete: "username", autocapitalize: "none", spellcheck: "false", required: true, maxlength: "50" });
  const password = field("login-password", t("auth.password"), { type: "password", autocomplete: "current-password", required: true, maxlength: "200" });
  const button = h("button", { type: "submit", class: "btn btn--primary btn--block btn--lg" }, t("auth.login.submit"));
  const form = h("form", { class: "card stack", novalidate: true }, username.node, password.node, button);
  submitter(form, status, button, async () => {
    const { next } = await passwordLogin(username.input.value.trim(), password.input.value);
    if (next) rerender();
    else await signedIn();
  });
  return form;
}

export async function loginView({ query, signedIn, rerender }) {
  const status = await authStatus();
  if (status.setup) return setupView(signedIn);
  if (status.step === "code") return codeView(signedIn, rerender);
  if (status.step === "password") return newPasswordView(signedIn);

  const errors = statusBox();
  const outcome = query.get("oidc");
  if (OIDC_OUTCOMES.includes(outcome)) errors.append(h("p", {}, t(`auth.oidc.${outcome}`, { name: status.oidc?.name ?? "" })));
  const oidcButton =
    status.oidc &&
    h("a", { class: "btn btn--secondary btn--block btn--lg", href: "/auth/oidc" }, icon("user"), t("auth.oidc.button", { name: status.oidc.name }));
  return page(
    t("auth.login.title"),
    null,
    errors,
    status.local_login && loginForm(errors, signedIn, rerender),
    status.local_login && oidcButton && h("p", { class: "auth-or muted small" }, t("auth.or")),
    oidcButton,
    status.dev && h("a", { class: "btn btn--ghost btn--block", href: "/auth/login" }, t("auth.dev")),
  );
}
