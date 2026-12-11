// Accords recette ↔ vin : carte « À boire avec » de la fiche recette, familles de plat,
// toutes les bouteilles d'une recette, « À cuisiner avec » d'une bouteille de vin ;
// recettes qui prennent une bouteille (cocktails d'un spiritueux, plats d'un vin).
// Chargé seulement quand les modules Cave et Recettes sont actifs tous les deux.
import { getBottleUses, getRecipe, getRecipeFamilies, getRecipeWines, getWineRecipes, saveRecipeFamilies } from "../api.js";
import { itemDot, itemTitle, windowBadge } from "../cellar-ui.js";
import { append, h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { formatMinutes, scaleIngredient } from "../quantities.js";
import { chip, recipePhoto, sheet, servingsText, todayIso } from "../recipe-ui.js";

const familyText = (family) => t(`pairing.family.${family}`);

// « Pour : tarte salée, charcuterie, fromage »
function forText(families) {
  return t("pairing.for", { list: families.map((family) => familyText(family).toLocaleLowerCase()).join(", ") });
}

function wineRow(item) {
  const place = [item.appellation || item.region, item.where.join(", ")].filter(Boolean).join(" · ");
  return h(
    "a",
    { class: "row row--link", href: `#/cave/${item.id}` },
    itemDot({ type: "wine", color: item.color }),
    h(
      "span",
      { class: "row__main row__main--col" },
      h("span", { class: "row__title" }, itemTitle(item), ["ending", "past"].includes(item.window) && [" ", windowBadge(item.window)]),
      place && h("span", { class: "muted small" }, place),
      h("span", { class: "pairing-why" }, item.reasons.map((family) => h("span", { class: "pill pill--base" }, familyText(family)))),
    ),
    icon("chev-r", "muted"),
  );
}

// Carte « À boire avec » : les bouteilles en cave qui vont avec la recette.
// Cachée si la personne n'a pas de cave ; le crayon ouvre les familles de plat.
export function recipeWinesCard(recipeId, { toast }) {
  const body = h("div", { class: "stack stack--sm" });
  const card = h(
    "section",
    { class: "card stack stack--sm", "aria-labelledby": "r-wine", hidden: true },
    h(
      "div",
      { class: "card-head" },
      h("h2", { class: "card-title", id: "r-wine" }, t("pairing.drink")),
      h("button", {
        type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("pairing.families.edit"), "data-focus-key": "families",
        onClick: () => familiesSheet(recipeId, { toast, onSaved: load }),
      }, icon("pencil")),
    ),
    body,
  );

  async function load() {
    let data;
    try {
      data = await getRecipeWines(recipeId, todayIso());
    } catch {
      card.hidden = true;
      return;
    }
    if (!data.families.length) {
      replaceChildren(body, h("p", { class: "muted small" }, t("pairing.families.none")));
    } else if (data.household === null) {
      card.hidden = true;
      return;
    } else if (!data.total) {
      replaceChildren(body, h("p", { class: "muted small" }, forText(data.families)), h("p", { class: "muted" }, t("pairing.wines.none")));
    } else {
      replaceChildren(
        body,
        h("p", { class: "muted small" }, forText(data.families)),
        h("div", { class: "group group--in-card" }, data.items.map(wineRow)),
        data.total > data.items.length && h("a", { class: "btn btn--ghost btn--block", href: `#/recettes/${recipeId}/vins` }, t("pairing.wines.all", { n: data.total })),
      );
    }
    card.hidden = false;
  }

  load();
  return card;
}

// Feuille « Familles de plat » : celles déduites de la recette, à corriger d'un appui.
// Revenir exactement aux familles déduites les laisse suivre la recette.
export async function familiesSheet(recipeId, { toast, onSaved }) {
  let data;
  try {
    data = await getRecipeFamilies(recipeId);
  } catch {
    toast(t("error.server"));
    return;
  }
  const chosen = new Set(data.families);
  const chips = h("div", { class: "chips chips--wrap" });
  const note = h("p", { class: "muted small" });
  const save = h("button", { type: "button", class: "btn btn--primary btn--block" }, t("common.save"));
  const sameAsDeduced = () => chosen.size === data.deduced.length && data.deduced.every((family) => chosen.has(family));

  function drawNote() {
    replaceChildren(
      note,
      sameAsDeduced()
        ? [t("pairing.families.deduced"), " ", h("span", { class: "pill pill--deduced" }, t("pairing.deduced"))]
        : t("pairing.families.manual"),
    );
  }
  append(chips, data.all.map((family) => {
    const button = h("button", {
      type: "button", class: "filter-chip filter-chip--tap", "aria-pressed": String(chosen.has(family)),
      onClick: () => {
        if (chosen.has(family)) chosen.delete(family);
        else chosen.add(family);
        button.setAttribute("aria-pressed", String(chosen.has(family)));
        drawNote();
      },
    }, familyText(family));
    return button;
  }));

  drawNote();
  const dialog = sheet(t("pairing.families.title"), h("div", { class: "stack" }, note, chips, save));
  save.addEventListener("click", async () => {
    save.disabled = true;
    try {
      await saveRecipeFamilies(recipeId, sameAsDeduced() ? null : data.all.filter((family) => chosen.has(family)));
      dialog.close();
      toast(t("pairing.families.saved"));
      onSaved?.();
    } catch {
      save.disabled = false;
      toast(t("error.save"));
    }
  });
}

// #/recettes/{id}/vins : toutes les bouteilles qui vont avec la recette.
export async function recipeWinesView({ params }) {
  const id = Number(params[0]);
  const [recipe, data] = await Promise.all([getRecipe(id), getRecipeWines(id, todayIso(), 200)]);
  return [
    h(
      "header",
      { class: "page-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: `#/recettes/${id}`, "aria-label": t("common.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, recipe.title), h("h1", { class: "title" }, t("pairing.drink"))),
    ),
    h(
      "div",
      { class: "stack stack--sm" },
      data.families.length > 0 && h("p", { class: "muted small" }, forText(data.families)),
      data.total
        ? h("div", { class: "group" }, data.items.map(wineRow))
        : h("p", { class: "card empty" }, t(data.families.length ? "pairing.wines.none" : "pairing.families.none")),
    ),
  ];
}

function recipeCard(recipe) {
  const details = [formatMinutes(recipe.total_minutes), servingsText("recipe.servings.count", recipe.servings, recipe.category)].filter(Boolean);
  return h(
    "a",
    { class: "recipe-card", href: `#/recettes/${recipe.id}` },
    recipePhoto(recipe.photo_id, { className: "recipe-card__photo" }),
    h(
      "span",
      { class: "recipe-card__main" },
      h("span", { class: "recipe-card__title" }, recipe.title),
      h("span", { class: "muted small" }, details.join(" · ")),
      h("span", { class: "chips" }, recipe.reasons.map((family) => chip(familyText(family)))),
    ),
  );
}

// Section « À cuisiner avec » d'une bouteille de vin ; rien si aucune recette ne va avec.
// title : false dans un bloc repliable qui porte déjà le titre ; onLoad(total) une fois chargé.
export function wineRecipesSection(itemId, { title = true, onLoad = null } = {}) {
  const section = h("section", { class: "stack stack--sm", "aria-labelledby": title ? "item-cook" : null, hidden: true });
  getWineRecipes(itemId, todayIso(), 3).then((data) => {
    onLoad?.(data.total);
    if (!data.total) return;
    replaceChildren(
      section,
      title && h("h3", { class: "card-title", id: "item-cook" }, t("pairing.cook")),
      h("p", { class: "muted small" }, forText(data.families)),
      h("div", { class: "stack stack--sm" }, data.recipes.map(recipeCard)),
    );
    section.hidden = false;
  }).catch(() => {});
  return section;
}

// Une recette qui prend la bouteille : la quantité, puis ce qui manque encore (stock et cave).
function useCard(recipe) {
  const details = [formatMinutes(recipe.total_minutes), servingsText("recipe.servings.count", recipe.servings, recipe.category)].filter(Boolean);
  const amount = recipe.ingredient.quantity != null ? scaleIngredient({ quantity: recipe.ingredient.quantity, quantity_max: null, unit: recipe.ingredient.unit }, 1).text : "";
  const used = recipe.whole ? t("recipe.cellar.uses.whole") : amount && t("recipe.cellar.uses.amount", { amount });
  const missing = recipe.missing == null ? null
    : recipe.missing.length ? h("span", { class: "small suggestion-missing" }, t("stock.suggest.missing", { list: recipe.missing.join(", ") }))
      : h("span", { class: "chips" }, chip(t("recipe.cellar.uses.ready"), "chip chip--accent"));
  return h(
    "a",
    { class: "recipe-card", href: `#/recettes/${recipe.id}` },
    recipePhoto(recipe.photo_id, { className: "recipe-card__photo" }),
    h(
      "span",
      { class: "recipe-card__main" },
      h("span", { class: "recipe-card__title" }, recipe.title),
      h("span", { class: "muted small" }, [used, ...details].filter(Boolean).join(" · ")),
      missing,
    ),
  );
}

// « Cocktails avec cette bouteille » (spiritueux) ou « Plats avec cette bouteille » (vin) ;
// rien si aucune recette ne la prend. onLoad(total) une fois chargé.
export function bottleUsesSection(itemId, { onLoad = null } = {}) {
  const section = h("section", { class: "stack stack--sm", "aria-labelledby": "item-uses", hidden: true });
  getBottleUses(itemId, todayIso()).then((data) => {
    onLoad?.(data.total);
    if (!data.total) return;
    replaceChildren(
      section,
      h("h3", { class: "card-title", id: "item-uses" }, t(data.kind === "drinks" ? "recipe.cellar.uses.drinks" : "recipe.cellar.uses.dishes")),
      h("div", { class: "stack stack--sm" }, data.recipes.map(useCard)),
      data.total > data.recipes.length && h("p", { class: "muted small" }, t("recipe.cellar.uses.more", { n: data.total - data.recipes.length })),
    );
    section.hidden = false;
  }).catch(() => onLoad?.(0));
  return section;
}
