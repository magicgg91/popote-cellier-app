import { h, icon } from "../dom.js";
import { t } from "../i18n.js";

export function recipesView() {
  return [
    h("header", { class: "page-head" }, h("h1", { class: "title page-head__text" }, t("recipes.title"))),
    h("div", { class: "card empty" }, icon("book", "icon--lg"), h("p", {}, t("recipes.empty"))),
  ];
}
