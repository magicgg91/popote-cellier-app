// Une recette face au stock d'un foyer : « Que me manque-t-il ? », puis le retrait après cuisson.
// Écrans des deux modules à la fois : ils ne s'ouvrent que si Recettes et Stock sont actifs.
import {
  ApiError, deductStock, forgetBottle, forgetIngredient, getIngredientBottles, getRecipeStock, openCellarBottle, rememberBottle, rememberIngredient,
  setCellarBottleLevel, takeOutCellarBottle,
} from "../api.js";
import { cellarErrorText, itemTitle, levelText, number, typeText } from "../cellar-ui.js";
import { segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLocale, t } from "../i18n.js";
import { scaleIngredient } from "../quantities.js";
import { formatDay, loadMeta, servingsText, sheet, todayIso } from "../recipe-ui.js";
import { shoppingActions } from "../shopping.js";
import { quantityText, unitText } from "./stock.js";

const servingsOf = (query) => {
  const asked = Number(query.get("personnes"));
  return Number.isInteger(asked) && asked >= 1 && asked <= 100 ? asked : null;
};

// Quantité d'un ingrédient dans l'unité de la recette (« 20 cl », « 3 »).
const recipeAmount = (quantity, unit) => (quantity == null ? "" : scaleIngredient({ quantity, quantity_max: null, unit }, 1).text);
const cap = (name) => name.charAt(0).toLocaleUpperCase() + name.slice(1);

function errorText(error) {
  const code = error instanceof ApiError ? error.detail?.code : null;
  return code && t(`stock.error.${code}`) !== `stock.error.${code}` ? t(`stock.error.${code}`) : t("error.server");
}

// Liste lisible de noms : « crème fraîche et lardons », « sel, poivre et muscade ».
function joinNames(names) {
  names = names.map((name, index) => (index === 0 ? cap(name) : name));
  if (names.length <= 1) return names.join("");
  return t("stock.recipe.and", { list: names.slice(0, -1).join(", "), last: names.at(-1) });
}

// En-tête commun : retour à la recette, nom de la recette, titre.
function head(back, subtitle, title) {
  return h(
    "header",
    { class: "page-head" },
    h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, subtitle), h("h1", { class: "title" }, title)),
  );
}

// Foyer dont on regarde le stock : un menu s'il y en a plusieurs.
function householdPicker(data, onChoose) {
  if (data.households.length < 2) return h("strong", {}, data.household.name);
  const button = h("button", { type: "button", class: "household-switch household-switch--inline", "aria-label": t("stock.household.current", { name: data.household.name }), onClick: () => {
    const dialog = sheet(
      t("stock.household.choose"),
      h("div", { class: "group" }, data.households.map((item) =>
        h("button", { type: "button", class: "row row--link row--button", "aria-current": item.id === data.household.id ? "true" : null, onClick: () => {
          dialog.close();
          onChoose(item.id);
        } }, h("span", { class: "row__main" }, h("span", { class: "row__title" }, item.name)), item.id === data.household.id && icon("check", "accent-text")),
      )),
    );
  } }, data.household.name, icon("chev-d", "icon--sm"));
  return button;
}

function noHousehold(data, back) {
  return [
    head(back, data.recipe.title, t("stock.recipe.title")),
    h("div", { class: "card empty" }, icon("basket", "icon--lg"), h("p", {}, t(data.households.length ? "stock.no_access" : "stock.no_household")),
      h("a", { class: "btn btn--primary", href: "#/stock" }, t("nav.stock"))),
  ];
}

// --- La cave dans les recettes (module Cave actif et cave du foyer visible)

// « Highland 12 ans · entamée, presque vide (¼) », « Gin des Côtes · à ouvrir · Salon › Bar ».
function cellarHint(found) {
  const { bottle } = found;
  if (!bottle) return t("recipe.cellar.no_bottle", { name: itemTitle(found.item) });
  let state;
  if (found.whole) state = t("recipe.cellar.whole");
  else if (bottle.status === "opened") state = bottle.level ? t(found.low ? "recipe.cellar.low" : "recipe.cellar.opened.level", { level: levelText(bottle.level) }) : t("recipe.cellar.opened");
  else state = t("recipe.cellar.closed");
  return [itemTitle(found.item), state, bottle.status === "opened" ? null : bottle.place].filter(Boolean).join(" · ");
}

// « 9 », « 7,50 »
const priceText = (price) => (Number.isInteger(price) ? number(price, 0) : price.toLocaleString(getLocale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

// Une fiche dans le choix de la bouteille : type, entamée ou prix, emplacement.
function choiceHint(entry) {
  const { item, bottle } = entry;
  if (item.early && bottle.status !== "opened") return [typeText(item), t("recipe.cellar.keep_until", { year: item.drink_from })].join(" · ");
  const state = bottle.status === "opened"
    ? [bottle.opened_on && t("cellar.opened.on", { date: formatDay(bottle.opened_on, { day: "numeric", month: "long" }) }), bottle.level && levelText(bottle.level)].filter(Boolean).join(", ")
    : bottle.price != null && t("cellar.bottle.price.value", { price: priceText(bottle.price) });
  return [typeText(item), state, bottle.place].filter(Boolean).join(" · ");
}

const GROUP_SHOWN = 5;

// Choisir la bouteille d'un ingrédient ; Popote s'en souvient pour ce foyer. Entamées
// d'abord, puis en cave (la moins chère d'abord), puis celles à garder.
async function chooseBottle(data, item, { toast, rerender }, everything = false) {
  let options;
  try {
    options = await getIngredientBottles({ household: data.household.id, name: item.name, quantity: item.quantity, unit: item.unit, all: everything ? 1 : null, day: todayIso() });
  } catch (error) {
    toast(cellarErrorText(error));
    return;
  }
  const save = async (action) => {
    try {
      await action();
      dialog.close();
      rerender();
    } catch (error) {
      toast(cellarErrorText(error));
    }
  };
  const current = item.cellar?.item.id;
  const choice = (entry) => h("button", { type: "button", class: "row row--link row--button", "aria-current": entry.item.id === current ? "true" : null,
    onClick: () => save(() => rememberBottle(data.household.id, item.name, entry.item.id)) },
  h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, itemTitle(entry.item)),
    h("span", { class: entry.item.early && entry.bottle.status !== "opened" ? "small warn-text" : "muted small" }, choiceHint(entry))),
  entry.item.id === current && icon("check", "accent-text"));
  // Un groupe long montre ses premières fiches (et celle retenue), le reste sur demande.
  const group = (entries) => {
    const box = h("div", { class: "group" });
    const shown = entries.filter((entry, index) => index < GROUP_SHOWN || entry.item.id === current);
    const rest = entries.length - shown.length;
    replaceChildren(box, shown.map(choice), rest > 0 && h("button", { type: "button", class: "row row--link row--button", "aria-expanded": "false", onClick: () => {
      replaceChildren(box, entries.map(choice));
      box.querySelector("button")?.focus();
    } }, h("span", { class: "row__main" }, h("span", { class: "row__title" }, t("recipe.cellar.choose.more", { n: rest }))), icon("chev-d", "muted")));
    return box;
  };
  const groups = [["opened", "recipe.cellar.group.opened"], ["cellar", "recipe.cellar.group.cellar"], ["keep", "recipe.cellar.group.keep"]]
    .filter(([key]) => options.groups[key].length > 0)
    .map(([key, title]) => h("section", { class: "stack stack--xs" }, h("h3", { class: "section-title" }, t(title)), group(options.groups[key])));
  const whole = item.cellar?.whole;
  const dialog = sheet(
    t("recipe.cellar.choose.title", { name: item.name }),
    h("p", { class: "muted small" }, whole && `${t("recipe.cellar.choose.whole", { amount: recipeAmount(item.quantity, item.unit) })} `, t("stock.recipe.link.text")),
    groups.length ? groups : h("p", { class: "card empty" }, t(everything ? "recipe.cellar.choose.empty_all" : "recipe.cellar.choose.empty")),
    !everything && h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => {
      dialog.close();
      chooseBottle(data, item, { toast, rerender }, true);
    } }, t("recipe.cellar.choose.all")),
    h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => save(() => rememberBottle(data.household.id, item.name, null)) },
      t("recipe.cellar.choose.none", { name: item.name })),
    options.link !== "auto" && h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => save(() => forgetBottle(data.household.id, item.name)) },
      t("recipe.cellar.choose.auto")),
  );
}

// --- Que me manque-t-il ?

export async function recipeMissingView({ params, query, profile, toast, rerender }) {
  const id = Number(params[0]);
  const servings = servingsOf(query);
  const [data] = await Promise.all([getRecipeStock(id, { household: query.get("foyer"), servings }), loadMeta()]);
  const back = `#/recettes/${id}`;
  if (!data.household) return noHousehold(data, back);
  const canWrite = data.household.access === "write";
  const cellarOn = Boolean(data.cellar);
  const cellarWrite = data.cellar?.access === "write";
  const here = (household) => `#/recettes/${id}/stock?personnes=${data.servings}&foyer=${household}`;
  const tracked = data.items.filter((item) => item.status !== "untracked");
  const inStock = tracked.filter((item) => item.status === "ok");
  const inCellar = tracked.filter((item) => item.status === "cellar");
  const toBuy = tracked.filter((item) => item.status === "missing" || item.status === "partial");
  const untracked = data.items.filter((item) => item.status === "untracked");
  const picked = new Set(toBuy.map((item) => item.position));

  // Choisir le produit d'un ingrédient ; Popote s'en souvient pour ce foyer.
  function chooseProduct(item) {
    if (!canWrite) {
      if (cellarWrite) chooseBottle(data, item, { toast, rerender });
      return;
    }
    const save = async (action) => {
      try {
        await action();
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
          onClick: () => save(() => rememberIngredient(data.household.id, item.name, product.id)) },
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, product.name),
          h("span", { class: "muted small" }, [product.location, product.stock > 0 ? quantityText(product.stock, product.unit) : t("stock.out")].filter(Boolean).join(" · "))),
        item.product?.id === product.id && icon("check", "accent-text")),
      )),
      h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => save(() => rememberIngredient(data.household.id, item.name, null)) }, t("stock.recipe.link.untracked")),
      item.remembered && h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => save(() => forgetIngredient(data.household.id, item.name)) }, t("stock.recipe.link.auto")),
      cellarWrite && h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => {
        dialog.close();
        chooseBottle(data, item, { toast, rerender });
      } }, icon("wine"), t("recipe.cellar.choose.open")),
    );
  }

  const rowContent = (title, hint, warn = false) =>
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, title), hint && h("span", { class: warn ? "small warn-text" : "muted small" }, hint));
  const tappable = (item, content, extra) =>
    canWrite || cellarWrite
      ? h("button", { type: "button", class: "row row--link row--button", "aria-label": t("stock.recipe.link.edit", { name: item.name }), onClick: () => chooseProduct(item) }, content, extra)
      : h("div", { class: "row" }, content, extra);

  // À acheter : une case par ingrédient, cochée d'office.
  const buyList = h("div", { class: "group" });
  function drawBuy() {
    replaceChildren(buyList, toBuy.map((item) => {
      const amount = recipeAmount(item.quantity, item.unit);
      const stockText = item.product && quantityText(item.product.stock, item.product.unit);
      const hint = item.status === "partial"
        ? t("stock.recipe.partial", { missing: recipeAmount(item.missing, item.unit) || "", stock: stockText, needed: amount })
        : [amount, item.cellar ? cellarHint(item.cellar) : t(cellarOn && !item.product ? "recipe.cellar.nowhere" : "stock.recipe.none")].filter(Boolean).join(" · ");
      const box = h("button", {
        type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(picked.has(item.position)),
        "aria-label": t("stock.recipe.pick", { name: item.name }),
        onClick: () => {
          if (picked.has(item.position)) picked.delete(item.position);
          else picked.add(item.position);
          drawBuy();
        },
      }, icon("check", "icon--sm"));
      return h("div", { class: "pick-row" }, box, tappable(item, rowContent(cap(item.name), hint, item.status === "partial")));
    }));
    for (const button of actions.buttons) button.disabled = picked.size === 0;
  }

  // Liste de courses : ce qui manque, envoyé à Listo ou copié.
  const actions = shoppingActions(() => toBuy
    .filter((item) => picked.has(item.position))
    .map((item) => ({ name: item.name, amount: recipeAmount(item.status === "partial" ? item.missing : item.quantity, item.unit) })), { profile, toast });
  drawBuy();

  const stockRows = inStock.map((item) => {
    const amount = recipeAmount(item.quantity, item.unit);
    const sameName = item.product.name.toLocaleLowerCase() === item.name.toLocaleLowerCase();
    const hint = [sameName ? null : item.product.name, t("stock.recipe.have", { quantity: quantityText(item.product.stock, item.product.unit) })].filter(Boolean).join(" · ");
    return tappable(item, rowContent(amount ? `${cap(item.name)} · ${amount}` : cap(item.name), hint));
  });

  // Dans la cave : la bouteille trouvée, touchée pour en choisir une autre.
  const cellarRows = inCellar.map((item) => {
    const amount = recipeAmount(item.quantity, item.unit);
    const content = [h("span", { class: "module-icon module-icon--on" }, icon("wine")),
      rowContent(amount ? `${cap(item.name)} · ${amount}` : cap(item.name), cellarHint(item.cellar), item.cellar.low)];
    return cellarWrite
      ? h("button", { type: "button", class: "row row--link row--button", "aria-label": t("recipe.cellar.choose.edit", { name: item.name }), onClick: () => chooseBottle(data, item, { toast, rerender }) },
        content, icon("chev-r", "muted"))
      : h("div", { class: "row" }, content);
  });

  const have = inStock.length + inCellar.length;
  const summary = h(
    "div",
    { class: "card stock-score" },
    h("p", { class: "stock-score__value", "aria-hidden": "true" }, `${have}/${tracked.length}`),
    h("p", {}, t(cellarOn ? "recipe.cellar.score" : "stock.recipe.score.before", { n: have, total: tracked.length }), " ",
      householdPicker(data, (household) => (location.hash = here(household))), t("stock.recipe.score.after")),
  );

  const untrackedNames = untracked.map((item) => item.name);
  return [
    head(back, servingsText("stock.recipe.subtitle", data.servings, data.recipe.category, { title: data.recipe.title }), t("stock.recipe.title")),
    h(
      "div",
      { class: "stack stack--lg" },
      summary,
      toBuy.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": "to-buy" },
        h("h2", { class: "section-title", id: "to-buy" }, t("stock.recipe.to_buy")), buyList),
      inCellar.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": "in-cellar" },
        h("h2", { class: "section-title", id: "in-cellar" }, t("recipe.cellar.section")), h("div", { class: "group" }, cellarRows)),
      inStock.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": "in-stock" },
        h("h2", { class: "section-title", id: "in-stock" }, t("stock.recipe.in_stock")), h("div", { class: "group" }, stockRows)),
      h("p", { class: "muted small" },
        untracked.length > 0 && [t(untracked.length > 1 ? "stock.recipe.untracked.other" : "stock.recipe.untracked", { names: joinNames(untrackedNames) }), " "],
        (canWrite || cellarWrite) && t(cellarWrite ? "recipe.cellar.hint" : "stock.recipe.hint")),
      // Ingrédients non suivis : on peut quand même leur donner un produit.
      canWrite && untracked.length > 0 && h("div", { class: "filter-row filter-row--wrap" },
        untracked.map((item) => h("button", { type: "button", class: "filter-chip filter-chip--tap", "aria-label": t("stock.recipe.link.edit", { name: item.name }), onClick: () => chooseProduct(item) }, cap(item.name)))),
      toBuy.length > 0 && h("div", { class: "stack stack--sm" }, actions.node, h("p", { class: "muted small center" }, t("shopping.copy.hint"))),
      (canWrite || (cellarWrite && inCellar.length > 0)) && h("a", { class: "btn btn--ghost btn--block", href: `#/recettes/${id}/retrait?personnes=${data.servings}&foyer=${data.household.id}` },
        t(cellarWrite && inCellar.length > 0 ? "recipe.cellar.after.open" : "stock.deduct.open")),
    ),
  ];
}

// --- Retirer du stock après la cuisson

export async function recipeDeductView({ params, query, toast }) {
  const id = Number(params[0]);
  const servings = servingsOf(query);
  const [data] = await Promise.all([getRecipeStock(id, { household: query.get("foyer"), servings }), loadMeta()]);
  const back = `#/recettes/${id}`;
  if (!data.household) return noHousehold(data, back);
  const canWrite = data.household.access === "write";
  // Bouteilles de la cave prises par la recette : une action proposée chacune, à valider.
  const seen = new Set();
  const bottles = data.cellar?.access !== "write" ? [] : data.items
    .filter((item) => item.status === "cellar" && item.cellar?.bottle && !seen.has(item.cellar.bottle.id) && seen.add(item.cellar.bottle.id))
    .map((item) => ({ item, bottle: item.cellar.bottle, action: item.cellar.action ?? "none", level: String(item.cellar.bottle.level ?? 4) }));
  const title = bottles.length ? t("recipe.cellar.after.title") : t("stock.deduct.title");
  if (!canWrite && !bottles.length) return [head(back, data.recipe.title, title), h("p", { class: "notice" }, t("stock.error.read_only"))];

  // Ce qui peut être retiré : un produit avec du stock. Quantité proposée : le besoin,
  // au plus le stock. Unités qui ne se convertissent pas (« 1 tasse » pour un stock en
  // grammes) : cochée, à compléter, avec ce que dit la recette. Sans quantité (sel) : décochée.
  const rows = (canWrite ? data.items : [])
    .filter((item) => item.product && item.product.stock > 0)
    .map((item) => ({
      item,
      checked: item.needed != null || item.quantity != null,
      quantity: item.needed != null ? Math.min(item.needed, item.product.stock) : null,
      // Unité qui ne se convertit pas : « 1 tasse = … g », retenue d'office pour le produit.
      equiv: item.needed == null && item.quantity != null ? { per: null, remember: true } : null,
    }));
  const skipped = canWrite ? data.items.filter((item) => !["untracked", "cellar"].includes(item.status) && !(item.product && item.product.stock > 0)).map((item) => item.name) : [];

  const list = h("div", { class: "group" });
  const submit = h("button", { type: "button", class: "btn btn--primary btn--block btn--lg" });

  const parse = (text) => {
    const value = Number(String(text).trim().replace(",", "."));
    return String(text).trim() && Number.isFinite(value) && value > 0 ? value : null;
  };

  // « 1 tasse », « 1 pièce » : l'unité de la recette pour une équivalence.
  const oneOf = (unit) => (unit ? recipeAmount(1, unit) : t("stock.equiv.piece"));
  const equivText = (eq, product) => t("stock.equiv.line", { one: oneOf(eq.unit), quantity: quantityText(eq.quantity, product.unit) });

  function hintFor(row) {
    const { product } = row.item;
    if (!row.checked) return t("stock.deduct.unchecked");
    const known = row.item.equivalence;
    if (known && row.quantity != null) {
      const prefix = equivText(known, product);
      if (row.quantity >= product.stock - 1e-9) return `${prefix} · ${t("stock.deduct.all", { quantity: quantityText(product.stock, product.unit) })}`;
      return `${prefix} · ${t("stock.deduct.left", { quantity: quantityText(product.stock - row.quantity, product.unit) })}`;
    }
    if (row.quantity == null) {
      if (row.item.quantity == null || row.item.needed != null) return t("stock.deduct.quantity_needed");
      const amount = recipeAmount(row.item.quantity, row.item.unit);
      return product.unit
        ? t("stock.deduct.other_unit", { amount, unit: unitText(product.unit, 2) })
        : t("stock.deduct.other_unit.count", { amount });
    }
    if (row.quantity >= product.stock - 1e-9) return t("stock.deduct.all", { quantity: quantityText(product.stock, product.unit) });
    const first = product.lots[0];
    const firstDate = first?.use_by ?? first?.best_before;
    if (product.lots.length > 1 && firstDate) {
      return t("stock.deduct.lot_first", { date: formatDay(firstDate, { day: "numeric", month: "short", year: firstDate.slice(0, 4) === todayIso().slice(0, 4) ? undefined : "numeric" }) });
    }
    return t("stock.deduct.left", { quantity: quantityText(product.stock - row.quantity, product.unit) });
  }

  function drawSubmit() {
    const ready = rows.filter((row) => row.checked);
    const valid = ready.every((row) => row.quantity != null);
    const changes = bottles.filter((model) => model.action !== "none").length;
    submit.disabled = (ready.length === 0 && changes === 0) || !valid;
    submit.textContent = !valid ? t("stock.deduct.fix") : bottles.length ? t("recipe.cellar.after.submit") : ready.length > 1 ? t("stock.deduct.submit.other", { count: ready.length }) : ready.length === 1 ? t("stock.deduct.submit.one") : t("stock.deduct.submit.none");
  }

  function draw() {
    replaceChildren(list, rows.map((row, index) => {
      const { product } = row.item;
      const hint = h("span", { class: "muted small" }, hintFor(row));
      const input = h("input", {
        class: "field field--qty", id: `deduct-${index}`, inputmode: "decimal", autocomplete: "off",
        value: row.quantity != null ? String(Math.round(row.quantity * 1000) / 1000).replace(".", ",") : "",
        "aria-label": t("stock.deduct.quantity", { name: product.name }), disabled: !row.checked,
      });
      input.addEventListener("input", () => {
        row.quantity = parse(input.value);
        hint.textContent = hintFor(row);
        drawSubmit();
      });
      const box = h("button", {
        type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(row.checked), "aria-label": t("stock.deduct.pick", { name: product.name }),
        onClick: () => {
          row.checked = !row.checked;
          draw();
        },
      }, icon("check", "icon--sm"));
      const unit = h("span", { class: "muted small deduct-qty__unit" }, product.unit ? unitText(product.unit, 2) : "");
      const line = h("div", { class: `pick-row${row.checked ? "" : " pick-row--off"}` }, box,
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, product.name), hint),
        h("span", { class: "deduct-qty" }, input, unit));
      if (!row.equiv || !row.checked) return line;
      return h("div", { class: "deduct-block" }, line, equivEditor(row, index, input, hint));
    }));
    drawSubmit();
  }

  // Sous la ligne : « 1 tasse = [120] g » et « Retenir pour la farine ». La quantité à retirer
  // suit : celle de la recette × l'équivalence ; la taper directement change l'équivalence.
  function equivEditor(row, index, input, hint) {
    const { item } = row;
    const { product } = item;
    const per = h("input", {
      class: "field field--qty", id: `deduct-equiv-${index}`, inputmode: "decimal", autocomplete: "off",
      value: row.equiv.per != null ? String(Math.round(row.equiv.per * 1000) / 1000).replace(".", ",") : "",
      "aria-label": t("stock.equiv.amount", { one: oneOf(item.unit), name: product.name }),
    });
    const note = h("span", { class: "muted small" });
    const drawNote = () => {
      note.textContent = row.equiv.per != null
        ? t("stock.equiv.next", { one: oneOf(item.unit), quantity: quantityText(row.equiv.per, product.unit) })
        : t("stock.equiv.next.empty");
    };
    per.addEventListener("input", () => {
      row.equiv.per = parse(per.value);
      row.quantity = row.equiv.per != null ? Math.round(row.equiv.per * item.quantity * 1000) / 1000 : null;
      input.value = row.quantity != null ? String(row.quantity).replace(".", ",") : "";
      hint.textContent = hintFor(row);
      drawNote();
      drawSubmit();
    });
    input.addEventListener("input", () => {
      row.equiv.per = row.quantity != null ? row.quantity / item.quantity : null;
      per.value = row.equiv.per != null ? String(Math.round(row.equiv.per * 1000) / 1000).replace(".", ",") : "";
      drawNote();
    });
    drawNote();
    const remember = h("button", {
      type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(row.equiv.remember),
      "aria-labelledby": `deduct-remember-${index}`,
      onClick: () => {
        row.equiv.remember = !row.equiv.remember;
        remember.setAttribute("aria-checked", String(row.equiv.remember));
      },
    }, icon("check", "icon--sm"));
    return h("div", { class: "deduct-equiv" },
      h("label", { class: "deduct-equiv__line", for: `deduct-equiv-${index}` },
        h("span", {}, t("stock.equiv.prefix", { one: oneOf(item.unit) })), per,
        h("span", { class: "muted small deduct-qty__unit" }, product.unit ? unitText(product.unit, 2) : t("stock.equiv.pieces"))),
      h("div", { class: "deduct-equiv__remember" }, remember,
        h("span", { class: "row__main--col" },
          h("span", { id: `deduct-remember-${index}` }, t("stock.equiv.remember", { name: product.name })), note)));
  }

  // Cave : Rien, Ouvrir (bouteille fermée), Niveau, Sortir (bue) ; niveau ¼ à Pleine.
  const cellarList = h("div", { class: "group" });
  const doneText = (amount) => {
    if (!amount) return null;
    return t("recipe.cellar.after.used", { amount });
  };
  function drawCellar() {
    replaceChildren(cellarList, bottles.map((model, index) => {
      const { item, bottle } = model;
      const opened = bottle.status === "opened";
      const actions = ["none", ...(opened ? [] : ["open"]), "level", "out"];
      const state = [t(opened ? "cellar.status.opened" : "recipe.cellar.after.closed"), doneText(recipeAmount(item.quantity, item.unit))].filter(Boolean).join(" · ");
      const label = t("recipe.cellar.after.what", { name: itemTitle(item.cellar.item) });
      const choose = segmentedChoice(label, actions.map((action) => ({ id: action, content: t(`recipe.cellar.action.${action}`) })), model.action, (action) => {
        model.action = action;
        drawCellar();
        drawSubmit();
        cellarList.querySelector(`[data-focus-key="${CSS.escape(`${label}:${action}`)}"]`)?.focus();
      });
      const levelLabel = t("recipe.cellar.after.level", { name: itemTitle(item.cellar.item) });
      const levels = model.action === "level" && h("div", { class: "stack stack--xs" },
        h("p", { class: "muted small", id: `cellar-level-${index}` }, opened && bottle.level
          ? t("recipe.cellar.after.level_now", { level: levelText(bottle.level) })
          : t("recipe.cellar.after.level_new")),
        segmentedChoice(levelLabel, ["1", "2", "3", "4"].map((level) => ({ id: level, content: levelText(Number(level)) })), model.level, (level) => {
          model.level = level;
          drawCellar();
          cellarList.querySelector(`[data-focus-key="${CSS.escape(`${levelLabel}:${level}`)}"]`)?.focus();
        }));
      const note = model.action === "out" && h("p", { class: "muted small" }, t(item.cellar.whole ? "recipe.cellar.after.out_whole" : "recipe.cellar.after.out"));
      return h("div", { class: "cellar-after" },
        h("div", { class: "cellar-after__head" }, h("span", { class: "module-icon module-icon--on" }, icon("wine")),
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, itemTitle(item.cellar.item)), h("span", { class: "muted small" }, state))),
        choose, levels, note);
    }));
  }

  // Après le stock : l'action de chaque bouteille, dans l'ordre. Ouvrir puis Niveau pour une fermée.
  async function applyCellar() {
    const day = todayIso();
    let done = 0;
    for (const model of bottles) {
      const { bottle } = model;
      if (model.action === "open") await openCellarBottle(bottle.id, day);
      else if (model.action === "out") await takeOutCellarBottle(bottle.id, { status: "drunk" }, day);
      else if (model.action === "level") {
        if (bottle.status !== "opened") await openCellarBottle(bottle.id, day);
        await setCellarBottleLevel(bottle.id, Number(model.level), day);
      } else continue;
      done += 1;
    }
    return done;
  }

  submit.addEventListener("click", async () => {
    const items = rows.filter((row) => row.checked).map((row) => ({
      product_id: row.item.product.id,
      quantity: row.quantity,
      ...(row.equiv?.remember && row.equiv.per != null ? { remember: { unit: row.item.unit, quantity: row.equiv.per } } : {}),
    }));
    submit.disabled = true;
    let removed = 0;
    try {
      if (items.length) removed = (await deductStock(data.household.id, items, id)).removed;
    } catch (error) {
      toast(errorText(error));
      drawSubmit();
      return;
    }
    let changed = 0;
    try {
      changed = await applyCellar();
    } catch (error) {
      // Le stock est déjà à jour : on le dit, et la cave reste à finir depuis sa fiche.
      toast(removed ? t("recipe.cellar.after.partial") : cellarErrorText(error));
      location.hash = back;
      return;
    }
    if (changed) toast(removed ? t("recipe.cellar.after.done") : t(changed > 1 ? "recipe.cellar.after.done_cellar.other" : "recipe.cellar.after.done_cellar.one", { count: changed }));
    else toast(t(removed > 1 ? "stock.deduct.done.other" : "stock.deduct.done.one", { count: removed }));
    location.hash = back;
  });
  draw();
  drawCellar();

  return [
    head(back, t("stock.deduct.subtitle", { title: data.recipe.title }), title),
    h(
      "div",
      { class: "stack stack--lg" },
      h("div", { class: "card stack stack--sm" },
        h("p", { class: "strong" }, t("stock.deduct.lead")),
        h("p", {}, t(!bottles.length ? "stock.deduct.from" : canWrite ? "recipe.cellar.after.from" : "recipe.cellar.after.from_cellar"), " ",
          householdPicker(data, (household) => (location.hash = `#/recettes/${id}/retrait?personnes=${data.servings}&foyer=${household}`)), bottles.length ? "." : ""),
        (rows.length > 0 || bottles.length > 0) && h("p", { class: "muted small" }, t(bottles.length ? "recipe.cellar.after.lead" : "stock.deduct.uncheck"))),
      bottles.length > 0 && canWrite && rows.length > 0 && h("h2", { class: "section-title" }, t("recipe.cellar.after.stock")),
      rows.length > 0 ? list : !bottles.length && h("p", { class: "card empty" }, t("stock.deduct.nothing")),
      skipped.length > 0 && h("p", { class: "muted small" }, t("stock.deduct.skipped", { names: joinNames(skipped) })),
      bottles.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": "after-cellar" },
        h("h2", { class: "section-title", id: "after-cellar" }, t("recipe.cellar.after.cellar")), cellarList),
      (rows.length > 0 || bottles.length > 0) && submit,
      h("a", { class: "btn btn--ghost btn--block", href: back }, t("stock.deduct.later")),
    ),
  ];
}
