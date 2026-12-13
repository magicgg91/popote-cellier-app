// Éléments communs aux écrans de connexion et de compte : messages d'erreur, champs.
import { ApiError } from "./api.js";
import { pickerField } from "./components.js";
import { h } from "./dom.js";
import { t } from "./i18n.js";

// Codes d'erreur renvoyés par le serveur, chacun avec son texte « auth.error.<code> ».
const ERROR_CODES = [
  "credentials", "blocked", "disabled", "oidc_only", "local_login_off", "expired", "code_invalid",
  "username_invalid", "username_taken", "password_missing", "password_short", "password_long", "setup_done",
  "current_invalid", "password_unavailable", "last_admin", "self", "oidc_off", "oidc_taken", "admin_only",
  "not_found", "totp_enabled", "mismatch", "password_common", "reauthenticate", "oidc_linked",
  "confirm_mismatch",
];

export function authError(error, params = {}) {
  const code = error instanceof ApiError ? error.detail?.code : error?.code;
  if (ERROR_CODES.includes(code)) return t(`auth.error.${code}`, params);
  return t("error.server");
}

// Champ avec son étiquette ; « hint » : aide sous le champ.
export function field(id, label, props = {}, hint = null) {
  const input = h("input", { class: "field", id, name: id, ...props });
  return {
    input,
    node: h(
      "div",
      { class: "form-row" },
      h("label", { class: "label", for: id }, label),
      input.type === "date" || input.type === "time" ? pickerField(input) : input,
      hint && h("p", { class: "muted small field-hint" }, hint),
    ),
  };
}

export const passwordProps = (autocomplete) => ({ type: "password", autocomplete, minlength: "10", maxlength: "200", required: true });

// Soumission d'un formulaire : bouton occupé, message d'erreur dans « status ».
export function submitter(form, status, button, action, params = {}) {
  let busy = false;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    busy = true;
    button.disabled = true;
    status.replaceChildren();
    try {
      await action();
    } catch (error) {
      status.replaceChildren(h("p", {}, authError(error, params)));
      status.focus();
    } finally {
      busy = false;
      button.disabled = false;
    }
  });
}

// Liste des codes de secours, visibles une seule fois, avec un bouton pour les copier.
export function recoveryCodes(codes, toast) {
  const text = codes.join("\n");
  return h(
    "div",
    { class: "card stack" },
    h("p", { class: "row__title" }, t("security.recovery.title")),
    h("p", { class: "muted small" }, t("security.recovery.help")),
    h("ul", { class: "recovery-codes", "aria-label": t("security.recovery.title") }, codes.map((code) => h("li", {}, code))),
    h(
      "button",
      {
        type: "button",
        class: "btn btn--secondary",
        onClick: async () => {
          try {
            await navigator.clipboard.writeText(text);
            toast?.(t("security.recovery.copied"));
          } catch {
            toast?.(t("security.recovery.copy_failed"));
          }
        },
      },
      t("security.recovery.copy"),
    ),
  );
}
