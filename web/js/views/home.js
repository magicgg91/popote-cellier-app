import { h, icon } from "../dom.js";
import { getLocale, t } from "../i18n.js";

export function homeView({ profile }) {
  const today = new Intl.DateTimeFormat(getLocale(), { weekday: "long", day: "numeric", month: "long" }).format(new Date());
  return [
    h(
      "header",
      { class: "page-head" },
      h(
        "div",
        { class: "page-head__text" },
        h("p", { class: "muted small" }, today.charAt(0).toUpperCase() + today.slice(1)),
        h("h1", { class: "display" }, t("home.hello", { name: profile.user.name })),
      ),
    ),
    h(
      "div",
      { class: "card empty" },
      icon("home", "icon--lg"),
      h("p", {}, t("home.placeholder")),
    ),
  ];
}
