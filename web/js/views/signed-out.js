import { h, icon } from "../dom.js";
import { t } from "../i18n.js";

export function signedOutView() {
  return [
    h(
      "div",
      { class: "empty", style: "min-height: 70vh; align-content: center" },
      icon("logout", "icon--lg"),
      h("h1", { class: "title" }, t("signedout.title")),
      h("p", {}, t("signedout.text")),
      h("a", { class: "btn btn--primary", href: "/auth/login" }, t("signedout.login")),
    ),
  ];
}
