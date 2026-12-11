// Filtre « Avec mon stock » de la liste des recettes : celles qu'on peut faire avec le stock
// du foyer, puis celles où il manque un ou deux ingrédients. Chargé seulement avec le module Stock.
import { getStockSuggestions } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { listoAvailable } from "../listo.js";
import { formatMinutes } from "../quantities.js";
import { chip, formatDay, recipePhoto, sheet, servingsText, todayIso } from "../recipe-ui.js";
import { lower, shoppingActions } from "../shopping.js";

// Sans accents ni majuscules, pour chercher dans les titres.
const fold = (text) => String(text ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

export function suggestionCard(recipe) {
  const details = [formatMinutes(recipe.total_minutes), servingsText("recipe.servings.count", recipe.servings, recipe.category)].filter(Boolean);
  const href = `#/recettes/${recipe.id}`;
  return h(
    "a",
    { class: "recipe-card", href, "aria-current": location.hash.split("?")[0] === href ? "page" : null },
    recipePhoto(recipe.photo_id, { className: "recipe-card__photo" }),
    h(
      "span",
      { class: "recipe-card__main" },
      h("span", { class: "recipe-card__title" }, recipe.title),
      h("span", { class: "muted small" }, details.join(" · ")),
      recipe.missing.length > 0 && h("span", { class: "small suggestion-missing" }, t("stock.suggest.missing", { list: recipe.missing.map(lower).join(", ") })),
      (recipe.uses.length > 0 || recipe.bottles?.length > 0) && h("span", { class: "chips" },
        recipe.uses.length > 0 && chip(t("stock.suggest.uses", { list: recipe.uses.map(lower).join(", ") }), "chip chip--accent"),
        (recipe.bottles ?? []).map((name) => chip(t("recipe.cellar.chip", { name }), "chip chip--accent"))),
    ),
    recipe.favorite && h("span", { class: "recipe-card__fav", role: "img", "aria-label": t("recipe.favorite.on") }, icon("heart", "icon--sm")),
  );
}

// Les ingrédients manquants des recettes « presque », cochés, à envoyer à Listo ou à copier.
function openMissing(names, context) {
  const picked = new Set(names);
  const list = h("div", { class: "group" });
  const actions = shoppingActions(() => names.filter((name) => picked.has(name)).map((name) => ({ name, amount: "" })), context);
  const draw = () => {
    replaceChildren(list, names.map((name) => h(
      "div",
      { class: "pick-row" },
      h("button", {
        type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(picked.has(name)), "aria-label": t("shopping.pick", { name }),
        onClick: () => {
          if (picked.has(name)) picked.delete(name);
          else picked.add(name);
          draw();
        },
      }, icon("check", "icon--sm")),
      h("span", { class: "row__main" }, h("span", { class: "row__title" }, name)),
    )));
    for (const button of actions.buttons) button.disabled = picked.size === 0;
  };
  draw();
  sheet(t("stock.suggest.shopping"), h("div", { class: "stack" }, list, actions.node));
}

// « Boissons » : seulement les cocktails et autres boissons, gardé le temps de la session.
let drinksOnly = false;

// Contenu de la liste quand le filtre est choisi ; q filtre sur le titre.
export async function stockSuggestions({ q, profile, toast }) {
  const data = await getStockSuggestions(null, todayIso());
  if (!data.household) return [h("p", { class: "card empty" }, t("stock.suggest.no_household"))];
  const hasDrinks = [...data.ready, ...data.almost].some((recipe) => recipe.category === "drink");
  const body = h("div", { class: "stack stack--sm" });
  const toggle = hasDrinks && h("div", { class: "filter-row", role: "group", "aria-label": t("recipe.cellar.drinks.label") },
    [false, true].map((only) => h("button", {
      type: "button", class: "filter-chip", "aria-pressed": String(drinksOnly === only), "data-focus-key": `drinks:${only}`,
      onClick: () => {
        drinksOnly = only;
        for (const button of toggle.children) button.setAttribute("aria-pressed", String(button === toggle.children[only ? 1 : 0]));
        replaceChildren(body, draw());
      },
    }, t(only ? "recipe.cellar.drinks" : "recipe.cellar.drinks.all"))));
  const draw = () => suggestionLists(data, q, profile, toast, hasDrinks && drinksOnly);
  replaceChildren(body, draw());
  return [toggle, body];
}

function suggestionLists(data, q, profile, toast, drinks) {
  const wanted = fold(q);
  const keep = (recipe) => (!wanted || fold(recipe.title).includes(wanted)) && (!drinks || recipe.category === "drink");
  const ready = data.ready.filter(keep);
  const almost = data.almost.filter(keep);
  const missing = [...new Map(almost.flatMap((recipe) => recipe.missing).map((name) => [fold(name), name])).values()];
  const soon = data.soon.map((product) => t("stock.suggest.soon.item", { name: lower(product.name), date: formatDay(product.date) })).join(", ");
  return [
    data.households.length > 1 && h("p", { class: "muted small" }, t("stock.suggest.household", { name: data.household.name })),
    data.soon.length > 0 && h("p", { class: "notice notice--warn", role: "status" }, icon("clock"), h("span", {}, t("stock.suggest.soon", { list: soon }))),
    !ready.length && !almost.length && h("p", { class: "card empty" }, t(q || drinks ? "recipes.nomatch" : "stock.suggest.none")),
    ready.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": "s-ready" },
      h("h2", { class: "section-title", id: "s-ready" }, t("stock.suggest.ready", { n: ready.length })),
      ready.map(suggestionCard)),
    almost.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": "s-almost" },
      h("h2", { class: "section-title", id: "s-almost" }, t("stock.suggest.almost", { n: almost.length })),
      almost.map(suggestionCard),
      h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => openMissing(missing, { profile, toast }) },
        icon(listoAvailable(profile) ? "send" : "copy"), tn(listoAvailable(profile) ? "stock.suggest.send" : "stock.suggest.copy", missing.length, { n: missing.length }))),
    h("p", { class: "muted small section-help" }, t("stock.suggest.basic")),
  ];
}
