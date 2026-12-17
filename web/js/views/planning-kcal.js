// Calories prévues dans le planning (réglage « Afficher la nutrition ») : la valeur par
// personne de chaque repas, le total du jour et la feuille qui le détaille. Le serveur
// donne `kcal` pour chaque repas : par personne (comme la fiche de la recette) et en tout
// (selon le nombre de personnes prévu). Un repas libre ou partagé n'est pas compté.
import { h, icon } from "../dom.js";
import { getLocale, t, tn } from "../i18n.js";
import { sheet } from "../recipe-ui.js";

const MOMENTS = ["breakfast", "lunch", "snack", "dinner"];

const formats = new Map();
function number(value) {
  const locale = getLocale();
  if (!formats.has(locale)) formats.set(locale, new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }));
  return formats.get(locale).format(value);
}

const counted = (meal) => meal.kcal?.per_person != null;

// « ≈ 190 kcal/pers. », ou « non compté » (repas libre, recette sans valeur).
export function mealKcalText(meal) {
  return counted(meal) ? t("planning.kcal.meal", { n: number(meal.kcal.per_person) }) : t("planning.kcal.none");
}

// Total d'un jour : par personne (quelqu'un qui mange chacun des repas comptés) et en tout.
export function dayKcal(meals) {
  const found = meals.filter(counted);
  return {
    count: found.length,
    perPerson: found.reduce((sum, meal) => sum + meal.kcal.per_person, 0),
    total: found.reduce((sum, meal) => sum + meal.kcal.total, 0),
  };
}

// Bouton « ≈ 652 kcal/pers. › » : rien si aucun repas du jour n'est compté.
export function dayKcalButton(meals, shared, title) {
  const sum = dayKcal(meals);
  if (!sum.count) return null;
  return h("button", { type: "button", class: "plan-kcal", "data-focus-key": `kcal:${title}`, onClick: () => dayKcalSheet(meals, shared, title) },
    t("planning.kcal.meal", { n: number(sum.perPerson) }),
    h("span", { class: "visually-hidden" }, t("planning.kcal.more", { day: title })),
    icon("chev-r", "icon--xs"));
}

// Ordinateur : la case de la ligne « Total » sous la grille.
export function dayKcalCell(meals, shared, title) {
  const sum = dayKcal(meals);
  if (!sum.count) return null;
  return h("button", { type: "button", class: "week-kcal", "data-focus-key": `kcal:${title}`, onClick: () => dayKcalSheet(meals, shared, title) },
    h("strong", {}, t("planning.kcal.value", { n: number(sum.perPerson) })),
    h("span", { class: "muted small" }, t("planning.kcal.col.person")),
    h("span", { class: "muted small" }, t("planning.kcal.all", { n: number(sum.total) })),
    h("span", { class: "visually-hidden" }, t("planning.kcal.more", { day: title })));
}

function skipText(meal) {
  if (!meal.recipe) return t("planning.kcal.skip.free", { title: meal.label });
  return t("planning.kcal.skip.recipe", { title: meal.recipe.title });
}

export function dayKcalSheet(meals, shared, title) {
  const order = (meal) => MOMENTS.indexOf(meal.moment);
  const sorted = [...meals].sort((a, b) => order(a) - order(b));
  const sum = dayKcal(sorted);
  const cell = (meal, key) => (counted(meal) ? number(meal.kcal[key]) : "—");
  const skipped = sorted.filter((meal) => !counted(meal)).map(skipText);
  for (const meal of shared) skipped.push(t("planning.kcal.skip.shared", { title: meal.title }));
  const partial = sorted.filter((meal) => counted(meal) && meal.kcal.partial);
  sheet(
    t("planning.kcal.title", { day: title }),
    h("table", { class: "plan-kcal-table" },
      h("thead", {}, h("tr", {},
        h("th", { scope: "col" }, t("planning.kcal.col.meal")),
        h("th", { scope: "col", class: "num" }, t("planning.kcal.col.person")),
        h("th", { scope: "col", class: "num" }, t("planning.kcal.col.total")))),
      h("tbody", {}, sorted.map((meal) => h("tr", {},
        h("th", { scope: "row" },
          h("span", { class: "muted" }, t(`planning.moment.${meal.moment}`), " · "), meal.recipe ? meal.recipe.title : meal.label,
          meal.recipe && h("span", { class: "muted small plan-kcal-table__sub" }, tn("planning.people", meal.servings ?? meal.recipe.servings, { n: meal.servings ?? meal.recipe.servings }))),
        h("td", { class: "num" }, cell(meal, "per_person")),
        h("td", { class: "num" }, cell(meal, "total"))))),
      h("tfoot", {}, h("tr", {},
        h("th", { scope: "row" }, t("planning.kcal.day.total")),
        h("td", { class: "num" }, t("planning.kcal.about", { n: number(sum.perPerson) })),
        h("td", { class: "num" }, t("planning.kcal.about", { n: number(sum.total) }))))),
    h("p", { class: "muted small" }, t("planning.kcal.explain")),
    skipped.length > 0 && h("div", { class: "notice notice--warn small" }, icon("info", "icon--xs"),
      h("div", { class: "stack stack--xs" }, skipped.map((text) => h("p", {}, text)))),
    partial.length > 0 && h("p", { class: "muted small" }, t("planning.kcal.partial", { titles: partial.map((meal) => meal.recipe.title).join(", ") })),
    h("p", { class: "muted small" }, t("planning.kcal.source")),
  );
}
