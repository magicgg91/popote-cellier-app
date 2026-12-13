// Courses de la semaine : les ingrédients des repas à venir, face au stock du foyer si le
// module Stock est actif et que la personne y a accès, sinon la liste brute à décocher.
// Le même écran sert aux courses d'un repas partagé (les recettes que nous y apportons).
// Rien n'est retiré du stock : on prévoit seulement.
import { ApiError, forgetIngredient, getMealShopping, getPlanningShopping, rememberIngredient } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { scaleIngredient } from "../quantities.js";
import { loadMeta, sheet, todayIso } from "../recipe-ui.js";
import { shoppingActions } from "../shopping.js";
import { currentMoment, mondayOf, weekRange, whenText } from "./planning.js";
import { quantityText } from "../stock-text.js";

const IN_STOCK_SHOWN = 3;
const cap = (text) => text.charAt(0).toLocaleUpperCase() + text.slice(1);
const enabled = (profile, id) => profile.modules.some((module) => module.id === id && module.enabled);
// Quantité dans l'unité de la recette (« 20 cl », « 3 »).
const recipeAmount = (quantity, unit) => (quantity == null ? "" : scaleIngredient({ quantity, quantity_max: null, unit }, 1).text);

function errorText(error) {
  const code = error instanceof ApiError ? error.detail?.code : null;
  return code && t(`stock.error.${code}`) !== `stock.error.${code}` ? t(`stock.error.${code}`) : t("error.server");
}

// Quantité d'une ligne : dans l'unité du produit si elle est suivie, sinon celle de la recette.
function amountOf(item, value) {
  if (value == null) return "";
  return item.product ? quantityText(value, item.unit) : recipeAmount(value, item.unit);
}

// Ce que demandent les recettes quand le besoin ne se compte pas dans l'unité du produit.
function recipeAmounts(item) {
  return item.uses.map((use) => recipeAmount(use.quantity, use.unit)).filter(Boolean).join(" + ");
}

function head(back, subtitle, title) {
  return h(
    "header",
    { class: "page-head" },
    h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, subtitle), h("h1", { class: "title" }, title)),
  );
}

// Lien vers l'écran, depuis la semaine.
export function shoppingHref(start, household, skip = []) {
  const query = new URLSearchParams({ debut: start, ...(household ? { foyer: household } : {}), ...(skip.length ? { sauf: skip.join(",") } : {}) });
  return `#/semaine/courses?${query}`;
}

// Résumé pour l'entrée de la semaine : « 5 ingrédients à acheter pour 4 repas ».
export function shoppingSummary(data) {
  const meals = data.meals.filter((meal) => meal.counted).length;
  if (!data.stock) return tn("planning.shopping.entry.raw", data.items.length, { n: data.items.length, meals: tn("planning.shopping.meals", meals, { n: meals }) });
  const buy = data.items.filter((item) => item.status === "buy").length;
  if (!buy) return tn("planning.shopping.entry.none", meals, { meals: tn("planning.shopping.meals", meals, { n: meals }) });
  return tn("planning.shopping.entry", buy, { n: buy, meals: tn("planning.shopping.meals", meals, { n: meals }) });
}

export function shoppingParams(start, household, skip) {
  return { household, start, day: todayIso(), from_moment: currentMoment(), skip: skip?.length ? skip.join(",") : null };
}

export async function planningShoppingView({ query, profile, toast, rerender }) {
  const today = todayIso();
  const start = mondayOf(/^\d{4}-\d{2}-\d{2}$/.test(query.get("debut") ?? "") ? query.get("debut") : today);
  const skip = (query.get("sauf") ?? "").split(",").map(Number).filter((n) => Number.isInteger(n) && n !== 0);
  const [data] = await Promise.all([getPlanningShopping(shoppingParams(start, query.get("foyer"), skip)), loadMeta()]);
  const back = `#/semaine?${new URLSearchParams({ debut: start, ...(data.household ? { foyer: data.household.id } : {}) })}`;
  const subtitle = data.household ? `${weekRange(start)} · ${data.household.name}` : weekRange(start);
  const title = head(back, subtitle, t("planning.shopping.title"));
  if (!data.household || !data.meals.length) {
    return [title, h("div", { class: "card empty" }, icon("calendar", "icon--lg"), h("p", {}, t("planning.shopping.empty")),
      h("a", { class: "btn btn--secondary", href: back }, t("planning.shopping.back")))];
  }
  const counted = data.meals.filter((meal) => meal.counted);
  // Les recettes apportées à un repas partagé disent pour quel repas.
  const mealHint = (meal) => [cap(whenText(meal.day, meal.moment, today)), tn("planning.people", meal.servings, { n: meal.servings }), meal.shared && t("planning.shared.for", { title: meal.shared.title })].filter(Boolean).join(" · ");

  // --- Repas comptés
  function mealsSheet() {
    const chosen = new Set(counted.map((meal) => meal.id));
    const list = h("div", { class: "group" });
    const draw = () => replaceChildren(list, data.meals.map((meal) => {
      const on = chosen.has(meal.id);
      const box = h("button", {
        type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(on), "aria-label": t("planning.shopping.meal.pick", { title: meal.title }),
        onClick: () => {
          if (on) chosen.delete(meal.id);
          else chosen.add(meal.id);
          draw();
        },
      }, icon("check", "icon--sm"));
      return h("div", { class: `pick-row${on ? "" : " pick-row--off"}` }, box,
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, meal.title), h("span", { class: "muted small" }, mealHint(meal))));
    }));
    draw();
    const dialog = sheet(
      t("planning.shopping.meals.title"),
      h("div", { class: "stack" },
        h("p", { class: "muted" }, t("planning.shopping.meals.lead")),
        list,
        h("p", { class: "muted small" }, t(data.free ? "planning.shopping.meals.note.free" : "planning.shopping.meals.note")),
        h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => {
          dialog.close();
          location.hash = shoppingHref(start, data.household.id, data.meals.filter((meal) => !chosen.has(meal.id)).map((meal) => meal.id));
        } }, t("planning.shopping.meals.update"))),
    );
  }

  const mealsRange = () => {
    if (!counted.length) return t("planning.shopping.meals.none");
    const first = whenText(counted[0].day, counted[0].moment, today);
    const last = counted.at(-1);
    return cap(counted.length === 1 ? first : t("planning.shopping.range", { from: first, to: whenText(last.day, last.moment, today) }));
  };
  const mealsRow = h("button", { type: "button", class: "row row--link row--button", onClick: mealsSheet },
    icon("calendar"),
    h("span", { class: "row__main row__main--col" },
      h("span", { class: "row__title" }, tn("planning.shopping.counted", counted.length, { n: counted.length })),
      h("span", { class: "muted small" }, data.free ? `${mealsRange()} · ${t("planning.shopping.free")}` : mealsRange())),
    icon("chev-r", "muted"));
  return [title, shoppingContent(data, { profile, toast, rerender, today, mealsRow })];
}

// Courses d'un repas partagé : les recettes du livre que nous y apportons.
export async function mealShoppingView({ params, profile, toast, rerender }) {
  const today = todayIso();
  const [data] = await Promise.all([getMealShopping(params[0]), loadMeta()]);
  const back = `#/repas/${data.meal.id}`;
  const subtitle = [data.meal.title, data.household?.name].filter(Boolean).join(" · ");
  const title = head(back, subtitle, t("meals.shopping.title"));
  if (!data.household || !data.meals.length) {
    return [title, h("div", { class: "card empty" }, icon("basket", "icon--lg"), h("p", {}, t("meals.shopping.empty")),
      h("a", { class: "btn btn--secondary", href: back }, t("meals.shopping.back")))];
  }
  const mealsRow = h("div", { class: "row" }, icon("book", "muted"),
    h("span", { class: "row__main row__main--col" },
      h("span", { class: "row__title" }, data.meals.map((meal) => meal.title).join(", ")),
      h("span", { class: "muted small" }, [cap(whenText(data.meal.day, data.meal.moment, today)), ...data.meals.map((meal) => tn("planning.people", meal.servings, { n: meal.servings }))].join(" · "))));
  return [title, shoppingContent(data, { profile, toast, rerender, today, mealsRow })];
}

// La liste elle-même : à acheter, juste, en stock (ou la liste brute), et les actions.
function shoppingContent(data, { profile, toast, rerender, today, mealsRow }) {
  const canWrite = data.stock && data.access === "write";
  const buy = data.items.filter((item) => item.status === "buy");
  const low = data.items.filter((item) => item.status === "low");
  const ok = data.items.filter((item) => item.status === "ok");
  // Cochés d'office : ce qu'il faut acheter (toute la liste sans le stock).
  const picked = new Set(buy.map((item) => item.key));
  let showAll = false;

  // --- Choisir le produit d'un ingrédient (comme « Que me manque-t-il ? »)
  function chooseProduct(item) {
    const save = async (action) => {
      try {
        for (const name of item.names) await action(name);
        dialog.close();
        rerender();
      } catch (error) {
        toast(errorText(error));
      }
    };
    const dialog = sheet(
      t("stock.recipe.link.title", { name: item.name }),
      h("p", { class: "muted small" }, t("stock.recipe.link.text")),
      h("div", { class: "group" }, data.products.map((product) =>
        h("button", { type: "button", class: "row row--link row--button", "aria-current": item.product?.id === product.id ? "true" : null,
          onClick: () => save((name) => rememberIngredient(data.household.id, name, product.id)) },
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, product.name),
          h("span", { class: "muted small" }, [product.location, product.stock > 0 ? quantityText(product.stock, product.unit) : t("stock.out")].filter(Boolean).join(" · "))),
        item.product?.id === product.id && icon("check", "accent-text")),
      )),
      h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => save((name) => rememberIngredient(data.household.id, name, null)) }, t("stock.recipe.link.untracked")),
      item.remembered && h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => save((name) => forgetIngredient(data.household.id, name)) }, t("stock.recipe.link.auto")),
    );
  }

  // --- Un ingrédient : ce que chaque repas prend, ce qu'il reste après.
  function itemSheet(item) {
    const lines = item.uses.map((use) => {
      const taken = use.needed != null ? quantityText(use.needed, item.unit) : recipeAmount(use.quantity, use.unit);
      const after = item.product && use.needed != null
        ? (use.left < -1e-9
          ? h("span", { class: "small warn-text" }, t("planning.shopping.use.short", { quantity: quantityText(Math.min(-use.left, use.needed), item.unit) }))
          : h("span", { class: "muted small" }, t("planning.shopping.use.left", { quantity: quantityText(use.left, item.unit) })))
        : null;
      return h("div", { class: "row" },
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, use.title),
          h("span", { class: "muted small" }, `${cap(whenText(use.day, use.moment, today))} · ${tn("planning.people", use.servings, { n: use.servings })}`)),
        h("span", { class: "shop-use" }, h("span", {}, taken), after));
    });
    const product = item.product
      ? (item.product.stock > 0
        ? t("planning.shopping.item.product", { name: item.product.name, quantity: quantityText(item.product.stock, item.unit) })
        : t("planning.shopping.item.product.out", { name: item.product.name }))
      : data.stock ? t("planning.shopping.item.no_product") : t("planning.shopping.item.recipes");
    const verdict = item.status === "buy"
      ? t("planning.shopping.item.buy", { quantity: amountOf(item, item.missing) || recipeAmounts(item), when: whenText(item.first.day, item.first.moment, today) })
      : item.status === "low" ? t("planning.shopping.item.low", { quantity: quantityText(item.left, item.unit) })
        : item.status === "ok" ? t("planning.shopping.item.low", { quantity: quantityText(item.left, item.unit) }) : null;
    const dialog = sheet(
      cap(item.name),
      h("div", { class: "stack" },
        h("p", { class: "muted" }, product),
        h("div", { class: "group" }, lines),
        data.stock && verdict && h("p", { class: "muted small" }, verdict),
        canWrite && h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => {
          dialog.close();
          chooseProduct(item);
        } }, t(item.product ? "planning.shopping.item.change" : "planning.shopping.item.choose"))),
    );
  }

  // --- Les lignes
  function hintOf(item) {
    const when = whenText(item.first.day, item.first.moment, today);
    if (!data.stock) {
      const titles = [...new Set(item.uses.map((use) => use.title))].join(", ");
      return [amountOf(item, item.quantity), titles].filter(Boolean).join(" · ");
    }
    if (item.status === "buy") {
      if (item.product && item.product.stock > 0) {
        return t("planning.shopping.short", { missing: amountOf(item, item.missing), stock: quantityText(item.product.stock, item.unit), when });
      }
      return [amountOf(item, item.quantity) || recipeAmounts(item), t("planning.shopping.none"), when].filter(Boolean).join(" · ");
    }
    const below = item.product.threshold != null && item.left < item.product.threshold;
    return t(below ? "planning.shopping.low.threshold" : "planning.shopping.low", {
      needed: amountOf(item, item.quantity) || recipeAmounts(item), stock: quantityText(item.product.stock, item.unit), left: quantityText(item.left, item.unit),
    });
  }

  const rowContent = (item, title, hint, warn) => h("button", {
    type: "button", class: "row row--link row--button", "aria-label": t("planning.shopping.item.open", { name: item.name }), onClick: () => itemSheet(item),
  }, h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, title), hint && h("span", { class: warn ? "small warn-text" : "muted small" }, hint)),
  icon("chev-r", "muted"));

  const pickRow = (item) => {
    const box = h("button", {
      type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(picked.has(item.key)), "aria-label": t("stock.recipe.pick", { name: item.name }),
      onClick: () => {
        if (picked.has(item.key)) picked.delete(item.key);
        else picked.add(item.key);
        draw();
      },
    }, icon("check", "icon--sm"));
    const warn = data.stock && item.status === "buy" && item.product?.stock > 0;
    return h("div", { class: "pick-row" }, box, rowContent(item, cap(item.name), hintOf(item), warn));
  };

  const stockRow = (item) => {
    const amount = amountOf(item, item.quantity);
    const sameName = item.product.name.toLocaleLowerCase() === item.name.toLocaleLowerCase();
    const hint = [sameName ? null : item.product.name, t("stock.recipe.have", { quantity: quantityText(item.product.stock, item.unit) })].filter(Boolean).join(" · ");
    return rowContent(item, amount ? `${cap(item.name)} · ${amount}` : cap(item.name), hint);
  };

  // Vin et alcools que la cave du foyer a déjà : pas à acheter, la bouteille indiquée.
  const cellarRow = (entry) => h("a", { class: "row row--link", href: `#/cave/${entry.item_id}` },
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, cap(entry.name)), h("span", { class: "muted small" }, entry.bottle)),
    icon("chev-r", "muted"));

  const content = h("div", { class: "stack stack--lg" });
  const actions = shoppingActions(() => data.items
    .filter((item) => picked.has(item.key))
    .map((item) => ({ name: item.name, amount: item.status === "buy" ? amountOf(item, data.stock ? item.missing : item.quantity) : "" })), { profile, toast });
  const pickedNote = h("p", { class: "muted small center" });

  function section(id, label, rows) {
    const shown = rows.filter(Boolean);
    return shown.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": id },
      h("h2", { class: "section-title", id }, label), h("div", { class: "group" }, shown));
  }

  function draw() {
    const focused = document.activeElement?.getAttribute("aria-label");
    const tracked = buy.length + low.length + ok.length;
    const shown = showAll ? ok : ok.slice(0, IN_STOCK_SHOWN);
    const more = ok.length - shown.length;
    const hidden = data.untracked;
    replaceChildren(
      content,
      data.stock && tracked > 0 && h("div", { class: "card stock-score" },
        h("p", { class: "stock-score__value", "aria-hidden": "true" }, `${low.length + ok.length}/${tracked}`),
        h("p", {}, t("planning.shopping.score", { n: low.length + ok.length, total: tracked, household: data.household.name }))),
      h("div", { class: "group" }, mealsRow),
      !data.stock && h("p", { class: "notice" }, t(enabled(profile, "stock") ? "planning.shopping.raw.access" : "planning.shopping.raw")),
      data.stock
        ? [
          section("shop-buy", t("planning.shopping.to_buy"), buy.map(pickRow)),
          section("shop-low", t("planning.shopping.just"), low.map(pickRow)),
          section("shop-ok", t("planning.shopping.in_stock"), [
            ...shown.map(stockRow),
            more > 0 && h("button", { type: "button", class: "row row--link row--button", "aria-expanded": "false", onClick: () => {
              showAll = true;
              draw();
            } }, h("span", { class: "row__main" }, h("span", { class: "row__title" }, tn("planning.shopping.more", more, { n: more }))), icon("chev-d", "muted")),
          ]),
        ]
        : section("shop-all", t("planning.shopping.ingredients"), data.items.map(pickRow)),
      section("shop-cellar", t("recipe.cellar.section"), (data.cellar ?? []).map(cellarRow)),
      (hidden.length > 0 || canWrite) && h("p", { class: "muted small" },
        hidden.length > 0 && [tn("planning.shopping.untracked", hidden.length, { names: hidden.join(", ") }), " "],
        data.stock && t("planning.shopping.hint")),
      data.items.length > 0 && h("div", { class: "stack stack--sm" }, actions.node, pickedNote),
      data.items.length === 0 && !data.cellar?.length && h("p", { class: "card empty" }, t("planning.shopping.nothing")),
    );
    pickedNote.textContent = `${tn("planning.shopping.picked", picked.size, { n: picked.size })} ${t("planning.shopping.no_deduct")}`;
    for (const button of actions.buttons) button.disabled = picked.size === 0;
    if (focused) [...content.querySelectorAll("[aria-label]")].find((node) => node.getAttribute("aria-label") === focused)?.focus();
  }
  draw();
  return content;
}
