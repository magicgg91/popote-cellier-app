// Une recette face au stock d'un foyer : « Que me manque-t-il ? », puis le retrait après cuisson.
// Écrans des deux modules à la fois : ils ne s'ouvrent que si Recettes et Stock sont actifs.
import { ApiError, deductStock, forgetIngredient, getRecipeStock, rememberIngredient } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { scaleIngredient } from "../quantities.js";
import { formatDay, loadMeta, sheet, todayIso } from "../recipe-ui.js";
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

// --- Que me manque-t-il ?

export async function recipeMissingView({ params, query, profile, toast, rerender }) {
  const id = Number(params[0]);
  const servings = servingsOf(query);
  const [data] = await Promise.all([getRecipeStock(id, { household: query.get("foyer"), servings }), loadMeta()]);
  const back = `#/recettes/${id}`;
  if (!data.household) return noHousehold(data, back);
  const canWrite = data.household.access === "write";
  const here = (household) => `#/recettes/${id}/stock?personnes=${data.servings}&foyer=${household}`;
  const tracked = data.items.filter((item) => item.status !== "untracked");
  const inStock = tracked.filter((item) => item.status === "ok");
  const toBuy = tracked.filter((item) => item.status !== "ok");
  const untracked = data.items.filter((item) => item.status === "untracked");
  const picked = new Set(toBuy.map((item) => item.position));

  // Choisir le produit d'un ingrédient ; Popote s'en souvient pour ce foyer.
  function chooseProduct(item) {
    if (!canWrite) return;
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
    );
  }

  const rowContent = (title, hint, warn = false) =>
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, title), hint && h("span", { class: warn ? "small warn-text" : "muted small" }, hint));
  const tappable = (item, content, extra) =>
    canWrite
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
        : [amount, t("stock.recipe.none")].filter(Boolean).join(" · ");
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

  const summary = h(
    "div",
    { class: "card stock-score" },
    h("p", { class: "stock-score__value", "aria-hidden": "true" }, `${inStock.length}/${tracked.length}`),
    h("p", {}, t("stock.recipe.score.before", { n: inStock.length, total: tracked.length }), " ",
      householdPicker(data, (household) => (location.hash = here(household))), t("stock.recipe.score.after")),
  );

  const untrackedNames = untracked.map((item) => item.name);
  return [
    head(back, t("stock.recipe.subtitle", { title: data.recipe.title, n: data.servings }), t("stock.recipe.title")),
    h(
      "div",
      { class: "stack stack--lg" },
      summary,
      toBuy.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": "to-buy" },
        h("h2", { class: "section-title", id: "to-buy" }, t("stock.recipe.to_buy")), buyList),
      inStock.length > 0 && h("section", { class: "stack stack--sm", "aria-labelledby": "in-stock" },
        h("h2", { class: "section-title", id: "in-stock" }, t("stock.recipe.in_stock")), h("div", { class: "group" }, stockRows)),
      h("p", { class: "muted small" },
        untracked.length > 0 && [t(untracked.length > 1 ? "stock.recipe.untracked.other" : "stock.recipe.untracked", { names: joinNames(untrackedNames) }), " "],
        canWrite && t("stock.recipe.hint")),
      // Ingrédients non suivis : on peut quand même leur donner un produit.
      canWrite && untracked.length > 0 && h("div", { class: "filter-row filter-row--wrap" },
        untracked.map((item) => h("button", { type: "button", class: "filter-chip filter-chip--tap", "aria-label": t("stock.recipe.link.edit", { name: item.name }), onClick: () => chooseProduct(item) }, cap(item.name)))),
      toBuy.length > 0 && h("div", { class: "stack stack--sm" }, actions.node, h("p", { class: "muted small center" }, t("shopping.copy.hint"))),
      canWrite && h("a", { class: "btn btn--ghost btn--block", href: `#/recettes/${id}/retrait?personnes=${data.servings}&foyer=${data.household.id}` }, t("stock.deduct.open")),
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
  if (data.household.access !== "write") return [head(back, data.recipe.title, t("stock.deduct.title")), h("p", { class: "notice" }, t("stock.error.read_only"))];

  // Ce qui peut être retiré : un produit avec du stock. Quantité proposée : le besoin,
  // au plus le stock. Unités qui ne se convertissent pas (« 1 tasse » pour un stock en
  // grammes) : cochée, à compléter, avec ce que dit la recette. Sans quantité (sel) : décochée.
  const rows = data.items
    .filter((item) => item.product && item.product.stock > 0)
    .map((item) => ({
      item,
      checked: item.needed != null || item.quantity != null,
      quantity: item.needed != null ? Math.min(item.needed, item.product.stock) : null,
      // Unité qui ne se convertit pas : « 1 tasse = … g », retenue d'office pour le produit.
      equiv: item.needed == null && item.quantity != null ? { per: null, remember: true } : null,
    }));
  const skipped = data.items.filter((item) => item.status !== "untracked" && !(item.product && item.product.stock > 0)).map((item) => item.name);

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
    submit.disabled = ready.length === 0 || !valid;
    submit.textContent = !valid ? t("stock.deduct.fix") : ready.length > 1 ? t("stock.deduct.submit.other", { count: ready.length }) : ready.length === 1 ? t("stock.deduct.submit.one") : t("stock.deduct.submit.none");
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

  submit.addEventListener("click", async () => {
    const items = rows.filter((row) => row.checked).map((row) => ({
      product_id: row.item.product.id,
      quantity: row.quantity,
      ...(row.equiv?.remember && row.equiv.per != null ? { remember: { unit: row.item.unit, quantity: row.equiv.per } } : {}),
    }));
    submit.disabled = true;
    try {
      const result = await deductStock(data.household.id, items, id);
      toast(t(result.removed > 1 ? "stock.deduct.done.other" : "stock.deduct.done.one", { count: result.removed }));
      location.hash = back;
    } catch (error) {
      toast(errorText(error));
      drawSubmit();
    }
  });
  draw();

  return [
    head(back, t("stock.deduct.subtitle", { title: data.recipe.title }), t("stock.deduct.title")),
    h(
      "div",
      { class: "stack stack--lg" },
      h("div", { class: "card stack stack--sm" },
        h("p", { class: "strong" }, t("stock.deduct.lead")),
        h("p", {}, t("stock.deduct.from"), " ", householdPicker(data, (household) => (location.hash = `#/recettes/${id}/retrait?personnes=${data.servings}&foyer=${household}`))),
        rows.length > 0 && h("p", { class: "muted small" }, t("stock.deduct.uncheck"))),
      rows.length > 0 ? list : h("p", { class: "card empty" }, t("stock.deduct.nothing")),
      skipped.length > 0 && h("p", { class: "muted small" }, t("stock.deduct.skipped", { names: joinNames(skipped) })),
      rows.length > 0 && submit,
      h("a", { class: "btn btn--ghost btn--block", href: back }, t("stock.deduct.later")),
    ),
  ];
}
