// Stock du foyer : liste par emplacement avec filtres, fiche produit et ses lots.
import {
  ApiError, addQuickStock, addStockEquivalence, addStockLot, createHousehold, createStockProduct, deleteStockLot, deleteStockProduct, getStock, getStockProduct,
  deleteStockEquivalence, lookupBarcode, photoUrl, previewQuickStock, updateStockEquivalence, updateStockLot, updateStockProduct, uploadPhoto,
} from "../api.js";
import { field } from "../auth-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { selectBox } from "../components.js";
import { getLocale, pluralForm, t, tn } from "../i18n.js";
import { confirmAction, formatDay, sheet, todayIso } from "../recipe-ui.js";
import { cameraAvailable, startScanner, validBarcode } from "../scanner.js";
import { shoppingActions } from "../shopping.js";
import { listoAvailable, listoButton } from "../listo.js";
import { wasQueued } from "../offline.js";

const FILTERS = ["all", "soon", "below", "usual"];
const SHOPPING_FILTERS = ["below", "usual"];

// Quantité à racheter pour revenir au seuil ; rien si le seuil n'est pas fixé ou atteint.
function toRebuy(product) {
  if (product.threshold == null || product.quantity >= product.threshold) return "";
  return quantityText(product.threshold - product.quantity, product.unit);
}

// --- Textes communs

const numberFormats = new Map();
const number = (value) => {
  if (!numberFormats.has(getLocale())) numberFormats.set(getLocale(), new Intl.NumberFormat(getLocale(), { maximumFractionDigits: 2 }));
  return numberFormats.get(getLocale()).format(value);
};

export function unitText(unit, value) {
  if (!unit) return "";
  return t(pluralForm(value) === "one" ? `unit.${unit}` : `unit.${unit}.other`);
}

export function quantityText(value, unit) {
  return [number(value), unitText(unit, value)].filter(Boolean).join(" ");
}

function parseNumber(text) {
  const value = Number(String(text).trim().replace(",", "."));
  return String(text).trim() && Number.isFinite(value) ? value : null;
}

export const dayText = (iso) => formatDay(iso, { day: "numeric", month: "short", year: iso.slice(0, 4) === todayIso().slice(0, 4) ? undefined : "numeric" });

function errorText(error) {
  const code = error instanceof ApiError ? error.detail?.code : null;
  if (code && t(`stock.error.${code}`) !== `stock.error.${code}`) return t(`stock.error.${code}`);
  // fetch a échoué : pas de réseau (et la modification n'est pas de celles qui attendent).
  return error instanceof TypeError ? t("offline.unavailable") : t("error.server");
}

async function attempt(action, toast) {
  try {
    return await action();
  } catch (error) {
    toast(errorText(error));
    return null;
  }
}

// Badge de droite : sous le seuil, périmé, bientôt périmé, ou la date la plus proche.
function productBadge(product) {
  if (product.below) return h("span", { class: "badge badge--warn" }, t("stock.below"));
  if (!product.next_date) return null;
  const date = dayText(product.next_date);
  if (product.expired) return h("span", { class: "badge badge--danger" }, t("stock.expired", { date }));
  return h("span", { class: product.soon ? "badge badge--warn" : "muted small nowrap" }, t("stock.before", { date }));
}

function productHint(product) {
  const parts = [product.quantity > 0 ? quantityText(product.quantity, product.unit) : t("stock.out")];
  if (product.lots_count > 1) parts.push(t("stock.lots", { count: product.lots_count }));
  if (product.threshold != null) parts.push(t("stock.threshold.short", { quantity: quantityText(product.threshold, product.unit) }));
  if (product.usual) parts.push(t("stock.usual.short"));
  return parts.join(" · ");
}

// --- Liste

// Une ligne de produit, aussi utilisée par la recherche globale.
export function productRow(product) {
  return h(
    "a",
    { class: "row row--link", href: `#/stock/${product.id}` },
    h(
      "span",
      { class: "row__main row__main--col" },
      h("span", { class: "row__title" }, product.name),
      h("span", { class: product.quantity > 0 ? "muted small" : "small warn-text" }, productHint(product)),
    ),
    productBadge(product),
  );
}

export async function stockView({ query, profile, toast, rerender }) {
  const requested = query.get("foyer");
  const data = await getStock({ household: requested, day: todayIso() });
  const head = (...extra) => h("header", { class: "page-head" }, h("h1", { class: "title page-head__text" }, t("stock.title")), ...extra);

  if (!data.household) {
    const firstName = (profile.user.name || "").split(" ")[0];
    return [
      head(),
      h(
        "div",
        { class: "card empty" },
        icon("basket", "icon--lg"),
        h("p", {}, t(data.households.length ? "stock.no_access" : "stock.no_household")),
        h("button", { type: "button", class: "btn btn--primary", onClick: async () => {
          if (await attempt(() => createHousehold(t("stock.household.default", { name: firstName || profile.user.name })), toast)) rerender();
        } }, icon("plus"), t("stock.household.create")),
        h("a", { class: "btn btn--secondary", href: "#/reglages/foyers" }, t("stock.household.join")),
      ),
    ];
  }

  const { household, products, locations, counts } = data;
  const canWrite = household.access === "write";
  // Filtre demandé par un lien (tuile de l'accueil : ?filtre=soon).
  const asked = query.get("filtre");
  // Recherche passée par la recherche globale (« Tous » : ?q=…).
  const state = { filter: FILTERS.includes(asked) ? asked : "all", q: (query.get("q") ?? "").trim() };
  const results = h("div", { class: "stack stack--lg" });
  const chips = h("div", { class: "filter-row", role: "group", "aria-label": t("stock.filters") });

  function drawChips() {
    replaceChildren(
      chips,
      FILTERS.map((filter) =>
        h("button", {
          type: "button",
          class: "filter-chip filter-chip--tap",
          "aria-pressed": String(state.filter === filter),
          onClick: () => {
            state.filter = filter;
            drawChips();
            draw();
          },
        }, filter === "all" ? t("stock.filter.all") : t(`stock.filter.${filter}`, { count: counts[filter] })),
      ),
    );
  }

  const matches = (product) => {
    if (state.filter !== "all" && !product[state.filter]) return false;
    if (!state.q) return true;
    const fold = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
    return fold(`${product.name} ${product.brand}`).includes(fold(state.q));
  };

  function draw() {
    const shown = products.filter(matches);
    if (!products.length) {
      replaceChildren(
        results,
        h(
          "div",
          { class: "card empty" },
          icon("basket", "icon--lg"),
          h("p", {}, t("stock.empty")),
          canWrite && h("a", { class: "btn btn--primary", href: `#/stock/scanner?foyer=${household.id}` }, icon("plus"), t("stock.add")),
        ),
      );
      return;
    }
    if (!shown.length) {
      replaceChildren(results, h("p", { class: "card empty" }, t("stock.nomatch")));
      return;
    }
    const groups = [...locations.map((loc) => ({ name: loc.name, id: loc.id })), { name: t("stock.no_location"), id: null }]
      .map((group) => ({ ...group, items: shown.filter((p) => (p.location_id ?? null) === group.id) }))
      .filter((group) => group.items.length);
    replaceChildren(
      results,
      groups.map((group) =>
        h("section", { class: "stack stack--sm" }, h("h2", { class: "group-name" }, group.name), h("div", { class: "group" }, group.items.map(productRow))),
      ),
      // Sous le seuil ou habituels : les produits affichés, à coller dans une liste de courses.
      SHOPPING_FILTERS.includes(state.filter) &&
        h("div", { class: "stack stack--sm" },
          shoppingActions(() => shown.map((product) => ({ name: product.name, amount: toRebuy(product) })), { profile, toast }).node,
          h("p", { class: "muted small center" }, t("shopping.copy.hint"))),
    );
  }

  function openSwitcher() {
    const dialog = sheet(
      t("stock.household.choose"),
      h(
        "div",
        { class: "group" },
        data.households.map((item) =>
          h("a", {
            class: "row row--link",
            href: `#/stock?foyer=${item.id}`,
            "aria-current": item.id === household.id ? "true" : null,
            onClick: () => dialog.close(),
          },
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, item.name), item.access === "read" && h("span", { class: "muted small" }, t("stock.read_only"))),
          item.id === household.id && icon("check", "accent-text")),
        ),
      ),
      h("a", { class: "btn btn--ghost btn--block", href: "#/reglages/foyers", onClick: () => dialog.close() }, t("households.title")),
    );
  }

  const searchInput = h("input", {
    type: "search",
    class: "search__input",
    placeholder: t("stock.search"),
    "aria-label": t("stock.search"),
    enterkeyhint: "search",
    value: state.q,
  });
  searchInput.addEventListener("input", () => {
    state.q = searchInput.value.trim();
    draw();
  });

  drawChips();
  draw();
  const switcher =
    data.households.length > 1
      ? h("button", { type: "button", class: "household-switch", onClick: openSwitcher, "aria-label": t("stock.household.current", { name: household.name }) }, icon("home", "icon--sm"), household.name, icon("chev-d", "icon--sm"))
      : h("span", { class: "household-switch household-switch--static" }, icon("home", "icon--sm"), household.name);

  return [
    head(),
    h(
      "div",
      { class: "stack stack--sm list-head" },
      switcher,
      !canWrite && h("p", { class: "notice", role: "status" }, h("span", {}, h("strong", {}, t("stock.read_only")), " ", t("stock.read_only.text"))),
      products.length > 0 && [h("label", { class: "search" }, icon("search", "icon--sm"), searchInput), chips],
    ),
    results,
    // Réserve sous la liste : le bouton flottant ne cache pas la dernière ligne.
    canWrite && products.length > 0 && h("div", { class: "fab-space", "aria-hidden": "true" }),
    canWrite && products.length > 0 && h("a", { class: "fab", href: `#/stock/scanner?foyer=${household.id}`, "aria-label": t("stock.add") }, icon("plus")),
  ];
}

// --- Scanner : caméra, code tapé à la main, produit sans code-barres.

// Résultats de lecture gardés le temps d'ouvrir la fiche (la photo n'est téléchargée qu'une fois).
const lookups = new Map();

async function lookup(code, household) {
  const key = `${household}:${code}`;
  if (!lookups.has(key)) lookups.set(key, await lookupBarcode(code, household));
  return lookups.get(key);
}

export async function stockScanView({ query, toast, onLeave }) {
  const data = await getStock({ household: query.get("foyer"), day: todayIso() });
  if (!data.household || data.household.access !== "write") return [h("p", { class: "card empty" }, t("error.notfound"))];
  const household = data.household;
  const video = h("video", { class: "scanner__video", "aria-hidden": "true" });
  const cameraStatus = h("p", { class: "scanner__status", role: "status" });
  const camera = h("div", { class: "scanner" }, video, h("div", { class: "scanner__aim", "aria-hidden": "true" }), cameraStatus);
  const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const code = field("scan-code", t("stock.scan.code"), { inputmode: "numeric", autocomplete: "off", maxlength: "14", pattern: "[0-9]*", enterkeyhint: "search" });
  const search = h("button", { type: "submit", class: "btn btn--secondary btn--block" }, icon("search"), t("stock.scan.search"));
  let scanner = null;
  let busy = false;

  async function found(value) {
    if (busy) return;
    busy = true;
    scanner?.stop();
    replaceChildren(status);
    cameraStatus.textContent = t("stock.scan.looking");
    camera.classList.add("scanner--done");
    try {
      const result = await lookup(value, household.id);
      if (result.product_id) {
        toast(t("stock.scan.known"));
        location.hash = `#/stock/${result.product_id}?lot=1`;
      } else {
        location.hash = `#/stock/nouveau?foyer=${household.id}&code=${value}`;
      }
    } catch (error) {
      busy = false;
      cameraStatus.textContent = "";
      replaceChildren(status, h("p", {}, errorText(error)));
      status.focus();
    }
  }

  const form = h("form", { class: "card stack", novalidate: true }, code.node, search);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = code.input.value.replace(/\s/g, "");
    if (!validBarcode(value)) {
      replaceChildren(status, h("p", {}, t("stock.error.barcode_invalid")));
      status.focus();
      return;
    }
    found(value);
  });

  if (cameraAvailable()) {
    cameraStatus.textContent = t("stock.scan.aim");
    scanner = startScanner(video, found);
    scanner.ready.catch(() => {
      camera.classList.add("scanner--off");
      cameraStatus.textContent = t("stock.scan.no_camera");
    });
    onLeave(() => scanner.stop());
  } else {
    camera.classList.add("scanner--off");
    cameraStatus.textContent = t("stock.scan.no_camera");
  }

  return [
    h(
      "header",
      { class: "page-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: `#/stock?foyer=${household.id}`, "aria-label": t("common.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, household.name), h("h1", { class: "title" }, t("stock.scan.title"))),
    ),
    h(
      "div",
      { class: "stack stack--lg" },
      camera,
      status,
      form,
      h(
        "div",
        { class: "stack stack--sm" },
        h("a", { class: "btn btn--soft btn--block", href: `#/stock/saisie?foyer=${household.id}` }, icon("pencil"), t("stock.quick.title")),
        h("a", { class: "btn btn--ghost btn--block", href: `#/stock/nouveau?foyer=${household.id}` }, t("stock.scan.without")),
      ),
    ),
  ];
}

// --- Saisie rapide : « 6 œufs, 1 kg farine », aperçu relu avant l'ajout.

export async function stockQuickView({ query, toast }) {
  const data = await getStock({ household: query.get("foyer"), day: todayIso() });
  if (!data.household || data.household.access !== "write") return [h("p", { class: "card empty" }, t("error.notfound"))];
  const household = data.household;
  const back = `#/stock?foyer=${household.id}`;
  let items = [];
  let locations = data.locations;
  // Choix de la personne, gardés par ligne tapée quand l'aperçu se recalcule.
  const choices = new Map();
  const choiceFor = (item) => {
    if (!choices.has(item.key)) choices.set(item.key, { product_id: item.product_id, location_id: null, removed: false });
    return choices.get(item.key);
  };

  const input = h("textarea", {
    class: "field quick-text", id: "quick-text", rows: "4", maxlength: "4000",
    placeholder: t("stock.quick.placeholder"), autocomplete: "off", spellcheck: "false",
  });
  const list = h("div", { class: "group" });
  const preview = h("section", { class: "stack stack--sm", "aria-labelledby": "quick-preview", hidden: true },
    h("h2", { class: "section-title", id: "quick-preview" }, t("stock.quick.preview")), list,
    h("p", { class: "muted small" }, t("stock.quick.note")));
  const add = h("button", { type: "button", class: "btn btn--primary btn--block btn--lg", disabled: true }, t("stock.quick.add.none"));

  // Ce qu'une ligne ajoute : un lot sur un produit existant, ou un nouveau produit.
  function resolve(item) {
    const choice = choiceFor(item);
    if (choice.removed) return null;
    if (item.problem) return { ok: false, text: t(`stock.error.${item.problem}`) };
    if (choice.product_id) {
      const product = item.choices.find((c) => c.id === choice.product_id);
      if (product.quantity == null) return { ok: false, product, text: product.unit ? t("stock.quick.unit_mismatch", { unit: unitText(product.unit, 2) }) : t("stock.quick.unit_mismatch.piece") };
      const hint = [t("stock.quick.known"), product.location, `${quantityText(product.before, product.unit)} → ${quantityText(product.before + product.quantity, product.unit)}`].filter(Boolean).join(" · ");
      return { ok: true, product, quantity: product.quantity, unit: product.unit, name: product.name, text: hint, body: { product_id: product.id, quantity: product.quantity } };
    }
    if (item.choices.length > 1 && choice.product_id === undefined) return { ok: false, text: t("stock.quick.choose") };
    if (!item.new) return { ok: false, text: t("stock.quick.unit_unknown") };
    return {
      ok: true, quantity: item.new.quantity, unit: item.new.unit, name: item.name, text: t("stock.quick.new"),
      body: { name: item.name, quantity: item.new.quantity, unit: item.new.unit, location_id: choice.location_id },
    };
  }

  function draw() {
    const rows = items.filter((item) => !choiceFor(item).removed);
    preview.hidden = rows.length === 0;
    const resolved = rows.map((item) => [item, resolve(item)]);
    replaceChildren(
      list,
      resolved.map(([item, result]) => {
        const choice = choiceFor(item);
        const ambiguous = item.choices.length > 1;
        return h(
          "div",
          { class: "quick-row" },
          h("span", { class: "quick-row__qty" }, result.quantity != null ? quantityText(result.quantity, result.unit) : quantityText(item.typed_quantity, item.typed_unit)),
          h(
            "div",
            { class: "quick-row__main" },
            h("span", { class: "row__title" }, result.name ?? item.name),
            h("span", { class: result.ok ? "muted small" : "small warn-text" }, result.text),
            ambiguous && chipChoice(t("stock.quick.which", { name: item.name }), [...item.choices.map((c) => ({ id: c.id, label: c.name })), { id: null, label: t("stock.quick.new.short") }],
              choice.product_id === undefined ? undefined : choice.product_id, (id) => {
                choice.product_id = id;
                draw();
              }),
            !choice.product_id && result.ok && locations.length > 0 && chipChoice(t("stock.location"), locations.map((loc) => ({ id: loc.id, label: loc.name })), choice.location_id, (id) => {
              choice.location_id = id;
            }, { optional: true }),
          ),
          h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("stock.quick.remove", { name: result.name ?? item.name }), onClick: () => {
            choice.removed = true;
            draw();
          } }, icon("close")),
        );
      }),
    );
    const ready = resolved.filter(([, result]) => result.ok);
    const blocked = resolved.length > ready.length;
    add.disabled = ready.length === 0 || blocked;
    add.textContent = blocked ? t("stock.quick.fix") : ready.length === 0 ? t("stock.quick.add.none") : tn("stock.quick.add", ready.length, { count: ready.length });
    add.onclick = async () => {
      add.disabled = true;
      // Relu au moment de valider : l'emplacement choisi ne redessine pas la liste.
      const body = items.map(resolve).filter((result) => result?.ok).map((result) => result.body);
      const done = await attempt(() => addQuickStock(household.id, body, todayIso()), toast);
      if (!done) {
        add.disabled = false;
        return;
      }
      const count = done.added + done.created;
      toast(tn("stock.quick.done", count, { count }));
      location.hash = back;
    };
  }

  // Aperçu recalculé peu après la frappe.
  let timer = null;
  let asked = 0;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const ticket = ++asked;
      const text = input.value;
      if (!text.trim()) {
        items = [];
        draw();
        return;
      }
      const result = await attempt(() => previewQuickStock(household.id, text), toast);
      if (!result || ticket !== asked) return;
      // Pour plusieurs produits possibles, rien n'est choisi d'office.
      // Clé d'une ligne : son texte, et son rang s'il revient plusieurs fois.
      const seen = new Map();
      items = result.items.map((item) => {
        seen.set(item.raw, (seen.get(item.raw) ?? 0) + 1);
        return { ...item, key: `${item.raw}#${seen.get(item.raw)}`, product_id: item.choices.length > 1 ? undefined : item.product_id };
      });
      locations = result.locations;
      draw();
    }, 350);
  });
  draw();

  return [
    h(
      "header",
      { class: "page-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: `#/stock/scanner?foyer=${household.id}`, "aria-label": t("common.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, household.name), h("h1", { class: "title" }, t("stock.quick.title"))),
    ),
    h(
      "div",
      { class: "stack stack--lg" },
      h("div", { class: "card stack stack--sm" },
        h("label", { class: "label", for: "quick-text" }, t("stock.quick.label")),
        input,
        h("p", { class: "muted small field-hint" }, t("stock.quick.hint"))),
      preview,
      add,
    ),
  ];
}

// --- Fiche produit (nouveau ou existant)

// Choix unique parmi des pastilles ; un second appui sur la pastille choisie l'enlève si « optional ».
function chipChoice(label, items, current, onChoose, { optional = false, disabled = false } = {}) {
  const root = h("div", { class: "filter-row filter-row--wrap", role: "radiogroup", "aria-label": label });
  let value = current;
  const draw = () =>
    replaceChildren(
      root,
      items.map((item) =>
        h("button", {
          type: "button",
          role: "radio",
          class: "filter-chip filter-chip--tap",
          "aria-checked": String(item.id === value),
          disabled,
          onClick: () => {
            value = optional && item.id === value ? null : item.id;
            onChoose(value);
            draw();
          },
        }, item.label),
      ),
    );
  draw();
  return root;
}

function labelled(label, control) {
  return h("div", { class: "form-row" }, h("p", { class: "label" }, label), control);
}

function lotSheet({ title, lot, unit, onSave, onDelete }) {
  const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const quantity = field("lot-qty", t("stock.quantity", { unit: unitText(unit, 2) || t("stock.unit.piece.other") }), { inputmode: "decimal", value: lot ? number(lot.quantity) : "", autocomplete: "off" });
  const useBy = field("lot-use-by", t("stock.use_by"), { type: "date", value: lot?.use_by ?? "" });
  const bestBefore = field("lot-best-before", t("stock.best_before"), { type: "date", value: lot?.best_before ?? "" });
  const purchased = field("lot-purchased", t("stock.purchased_on"), { type: "date", value: lot?.purchased_on ?? (lot ? "" : todayIso()) });
  const save = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t("common.save"));
  const form = h(
    "form",
    { class: "stack", novalidate: true },
    status, quantity.node, useBy.node, bestBefore.node, purchased.node, save,
    onDelete && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
      if (await onDelete()) dialog.close();
    } }, t("stock.lot.delete")),
  );
  const dialog = sheet(title, form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const value = parseNumber(quantity.input.value);
    if (!value || value <= 0) {
      replaceChildren(status, h("p", {}, t("stock.error.quantity_invalid")));
      status.focus();
      return;
    }
    save.disabled = true;
    const ok = await onSave({ quantity: value, use_by: useBy.input.value || null, best_before: bestBefore.input.value || null, purchased_on: purchased.input.value || null });
    save.disabled = false;
    if (ok) dialog.close();
  });
  quantity.input.focus();
}

// Unités proposées pour une équivalence : celles des recettes (« 1 tasse », « 1 pièce »…).
const EQUIV_UNITS = ["", "tsp", "tbsp", "cup", "glass", "pinch", "knob", "handful", "clove", "slice", "bunch", "sprig", "leaf", "can", "jar", "sachet", "packet", "cube", "stick", "g", "ml", "oz", "lb", "floz"];
const oneUnit = (unit) => (unit ? `1 ${t(`unit.${unit}`)}` : t("stock.equiv.piece"));

export function equivalenceText(eq, unit) {
  return t("stock.equiv.line", { one: oneUnit(eq.unit), quantity: quantityText(eq.quantity, unit) });
}

// Ajouter ou modifier une équivalence : « 1 [tasse] = [120] g ».
function equivalenceSheet({ title, eq, unit, taken, onSave, onDelete }) {
  const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const choices = EQUIV_UNITS.filter((key) => key !== unit && (key === eq?.unit || !taken.includes(key)));
  const select = h("select", { class: "field", id: "equiv-unit" },
    choices.map((key) => h("option", { value: key, selected: key === (eq ? eq.unit : choices[0]) }, oneUnit(key))));
  const amount = h("input", { class: "field field--qty", id: "equiv-qty", inputmode: "decimal", autocomplete: "off", value: eq ? number(eq.quantity) : "" });
  const save = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t("common.save"));
  const form = h(
    "form",
    { class: "stack", novalidate: true },
    status,
    h("div", { class: "equiv-form" },
      h("div", { class: "form-row" }, h("label", { class: "label", for: "equiv-unit" }, t("stock.equiv.unit")), selectBox(select)),
      h("span", { class: "equiv-form__eq", "aria-hidden": "true" }, "="),
      h("div", { class: "form-row" }, h("label", { class: "label", for: "equiv-qty" }, t("stock.equiv.value", { unit: unitText(unit, 2) || t("stock.equiv.pieces") })), amount)),
    h("p", { class: "muted small" }, t("stock.equiv.help")),
    save,
    onDelete && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
      if (await onDelete()) dialog.close();
    } }, t("stock.equiv.delete")),
  );
  const dialog = sheet(title, form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const value = parseNumber(amount.value);
    if (!value || value <= 0) {
      replaceChildren(status, h("p", {}, t("stock.error.quantity_invalid")));
      status.focus();
      return;
    }
    save.disabled = true;
    const ok = await onSave({ unit: select.value, quantity: value });
    save.disabled = false;
    if (ok) dialog.close();
  });
  (eq ? amount : select).focus();
}

function equivalenceOrigin(eq) {
  if (eq.source !== "deduct") return t("stock.equiv.manual");
  const date = dayText(eq.updated_at.slice(0, 10));
  return eq.recipe_title ? t("stock.equiv.from_recipe", { date, title: eq.recipe_title }) : t("stock.equiv.from_deduct", { date });
}

function lotText(lot) {
  const parts = [];
  if (lot.use_by) parts.push(t("stock.lot.use_by", { date: dayText(lot.use_by) }));
  if (lot.best_before) parts.push(t("stock.lot.best_before", { date: dayText(lot.best_before) }));
  if (lot.purchased_on) parts.push(t("stock.lot.purchased", { date: dayText(lot.purchased_on) }));
  return parts.join(" · ");
}

export async function stockProductView({ params, query, mode, profile, toast }) {
  const isNew = mode === "new";
  let product;
  let context;
  if (isNew) {
    const data = await getStock({ household: query.get("foyer"), day: todayIso() });
    if (!data.household) return [h("p", { class: "card empty" }, t("error.notfound"))];
    context = { household: data.household, locations: data.locations, units: data.units, categories: data.categories };
    product = { name: "", brand: "", category: "other", unit: "", location_id: data.locations[0]?.id ?? null, threshold: null, usual: false, barcode: null, photo_id: null, provenance: {} };
  } else {
    product = await getStockProduct(Number(params[0]), todayIso());
    context = { household: product.household, locations: product.locations, units: product.units, categories: product.categories };
  }
  // Code-barres scanné : fiche préremplie depuis Open Food Facts quand il y est.
  let scanned = null;
  const scannedCode = isNew && query.get("code");
  if (scannedCode && validBarcode(scannedCode) && context.household.access === "write") {
    scanned = await lookup(scannedCode, context.household.id).catch(() => ({ found: false, unavailable: true }));
    if (scanned.product_id) {
      location.hash = `#/stock/${scanned.product_id}?lot=1`;
      return [];
    }
    product.barcode = scannedCode;
    if (scanned.found) {
      const { quantity, ...fields } = scanned.fields;
      Object.assign(product, fields);
      product.firstQuantity = quantity ?? null;
      product.provenance = Object.fromEntries(Object.entries(scanned.origin).map(([key, confidence]) => [key, { source: "openfoodfacts", confidence }]));
    }
  }
  const canWrite = context.household.access === "write";
  const back = `#/stock?foyer=${context.household.id}`;
  const values = { ...product };
  const box = h("div", { class: "stack stack--lg" });
  const lotsBox = h("section", { class: "stack stack--sm", "aria-labelledby": "lots-title" });
  const equivBox = h("section", { class: "stack stack--sm", "aria-labelledby": "equiv-title" });
  const disabled = !canWrite;

  const name = field("p-name", t("stock.name"), { value: values.name, maxlength: "120", autocomplete: "off", required: true, disabled });
  const brand = field("p-brand", t("stock.brand"), { value: values.brand, maxlength: "80", autocomplete: "off", disabled });
  const barcode = field("p-barcode", t("stock.barcode"), { value: values.barcode ?? "", inputmode: "numeric", maxlength: "14", autocomplete: "off", disabled });

  // Provenance : une pastille près de chaque champ lu sur Open Food Facts, qui part dès qu'on le change.
  const origin = { ...(product.provenance ?? {}) };
  const imported = { name: values.name, brand: values.brand, unit: values.unit, photo: values.photo_id };
  const badges = {};
  const badge = (key) => {
    const entry = origin[key];
    const node = entry
      ? h("span", { class: `badge ${entry.confidence === "high" ? "badge--success" : "badge--warn"}`, title: t("stock.origin.from") }, t(entry.confidence === "high" ? "stock.origin.off" : "stock.origin.check"))
      : null;
    badges[key] = node;
    return node;
  };
  const forget = (key, value) => {
    if (value !== imported[key]) badges[key]?.remove();
    else if (badges[key] && !badges[key].isConnected) labelRows[key]?.append(badges[key]);
  };
  const labelRows = {};
  const withBadge = (control, key) => {
    const label = control.node.querySelector("label");
    labelRows[key] = h("div", { class: "label-row" });
    label.replaceWith(labelRows[key]);
    labelRows[key].append(label);
    const node = badge(key);
    if (node) labelRows[key].append(node);
    control.input.addEventListener("input", () => forget(key, control.input.value.trim()));
    return control.node;
  };
  const labelledBadge = (key, label, control) => {
    labelRows[key] = h("div", { class: "label-row" }, h("p", { class: "label" }, label), badge(key));
    return h("div", { class: "form-row" }, labelRows[key], control);
  };

  // Photo : celle d'Open Food Facts, ou une prise par la personne.
  const photoBox = h("div", { class: "product-photo" });
  const photoInput = h("input", { type: "file", accept: "image/*", class: "visually-hidden", tabindex: "-1", "aria-hidden": "true" });
  photoInput.addEventListener("change", async () => {
    const file = photoInput.files?.[0];
    photoInput.value = "";
    if (!file) return;
    try {
      values.photo_id = (await uploadPhoto(file)).id;
      forget("photo", values.photo_id);
      drawPhoto();
    } catch (error) {
      toast(error instanceof ApiError && [413, 415].includes(error.status) ? t("edit.photo.invalid") : t("error.save"));
    }
  });
  function drawPhoto() {
    replaceChildren(
      photoBox,
      values.photo_id && h("img", { class: "product-photo__img", src: photoUrl(values.photo_id, "thumb"), alt: "" }),
      h(
        "div",
        { class: "product-photo__actions" },
        labelRows.photo ?? (labelRows.photo = h("div", { class: "label-row" }, h("p", { class: "label" }, t("stock.photo")), badge("photo"))),
        h("div", { class: "filter-row" },
          h("button", { type: "button", class: "btn btn--soft btn--fit", onClick: () => photoInput.click() }, icon("camera"), t(values.photo_id ? "stock.photo.change" : "stock.photo.add")),
          values.photo_id && h("button", { type: "button", class: "btn btn--ghost btn--fit", onClick: () => {
            values.photo_id = null;
            forget("photo", null);
            drawPhoto();
          } }, t("stock.photo.remove")),
        ),
      ),
      photoInput,
    );
  }
  drawPhoto();
  const threshold = field("p-threshold", t("stock.threshold"), { inputmode: "decimal", value: values.threshold != null ? number(values.threshold) : "", autocomplete: "off", disabled });
  const usual = h("button", { type: "button", role: "switch", class: "switch", "aria-checked": String(values.usual), "aria-label": t("stock.usual"), disabled, onClick: () => {
    values.usual = !values.usual;
    usual.setAttribute("aria-checked", String(values.usual));
  } });
  const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });

  // Premier lot, pour un nouveau produit.
  const firstQty = isNew && field("p-qty", t("stock.quantity.first"), { inputmode: "decimal", autocomplete: "off", value: product.firstQuantity != null ? number(product.firstQuantity) : "" });
  const firstUseBy = isNew && field("p-use-by", t("stock.use_by"), { type: "date" });
  const firstBestBefore = isNew && field("p-best-before", t("stock.best_before"), { type: "date" });

  function drawLots() {
    if (isNew) return;
    const total = product.quantity;
    replaceChildren(
      lotsBox,
      h("h2", { class: "section-title", id: "lots-title" }, total > 0 ? t(product.lots.length > 1 ? "stock.in_stock.lots" : "stock.in_stock", { quantity: quantityText(total, product.unit), count: product.lots.length }) : t("stock.out")),
      product.lots.length > 0 &&
        h(
          "div",
          { class: "group" },
          product.lots.map((lot) => {
            const content = [h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, quantityText(lot.quantity, product.unit)), h("span", { class: "muted small" }, lotText(lot)))];
            return canWrite
              ? h("button", { type: "button", class: "row row--link row--button", "aria-label": t("stock.lot.edit", { quantity: quantityText(lot.quantity, product.unit) }), onClick: () => lotSheet({
                  title: t("stock.lot.edit.title"),
                  lot,
                  unit: product.unit,
                  onSave: async (value) => {
                    const next = await attempt(() => updateStockLot(lot.id, value), toast);
                    if (next) refresh(next);
                    if (wasQueued(next)) toast(t("offline.queued"));
                    return Boolean(next);
                  },
                  onDelete: async () => {
                    const ok = await confirmAction({ title: t("stock.lot.delete.title"), confirm: t("stock.lot.delete"), danger: true });
                    if (!ok) return false;
                    const next = await attempt(() => deleteStockLot(lot.id), toast);
                    if (next) refresh(next);
                    return Boolean(next);
                  },
                }) }, content, icon("pencil", "muted"))
              : h("div", { class: "row" }, content);
          }),
        ),
      canWrite && h("button", { type: "button", class: "btn btn--soft btn--block", onClick: addLotSheet }, icon("plus"), t("stock.lot.add")),
    );
  }

  function addLotSheet() {
    lotSheet({
      title: t("stock.lot.add"),
      unit: product.unit,
      onSave: async (value) => {
        const next = await attempt(() => addStockLot(product.id, value), toast);
        if (next) refresh(next);
        return Boolean(next);
      },
    });
  }

  // Équivalences : « 1 tasse = 120 g », pour retirer du stock une quantité donnée dans une autre unité.
  function drawEquivalences() {
    if (isNew) return;
    const list = product.equivalences ?? [];
    if (!canWrite && list.length === 0) {
      replaceChildren(equivBox);
      return;
    }
    const edit = (eq) => equivalenceSheet({
      title: eq ? t("stock.equiv.edit") : t("stock.equiv.add"),
      eq,
      unit: product.unit,
      taken: list.map((item) => item.unit),
      onSave: async (value) => {
        const next = await attempt(() => (eq ? updateStockEquivalence(eq.id, value) : addStockEquivalence(product.id, value)), toast);
        if (next) refresh(next);
        return Boolean(next);
      },
      onDelete: eq && (async () => {
        const ok = await confirmAction({ title: t("stock.equiv.delete.title", { line: equivalenceText(eq, product.unit) }), confirm: t("stock.equiv.delete"), danger: true });
        if (!ok) return false;
        const next = await attempt(() => deleteStockEquivalence(eq.id), toast);
        if (next) refresh(next);
        return Boolean(next);
      }),
    });
    replaceChildren(
      equivBox,
      h("h2", { class: "section-title", id: "equiv-title" }, t("stock.equiv.title")),
      h("div", { class: "group" },
        list.map((eq) => {
          const content = [
            h("span", { class: "row__icon row__icon--soft" }, icon("scale")),
            h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, equivalenceText(eq, product.unit)), h("span", { class: "muted small" }, equivalenceOrigin(eq))),
          ];
          return canWrite
            ? h("button", { type: "button", class: "row row--link row--button", "aria-label": t("stock.equiv.edit.one", { line: equivalenceText(eq, product.unit) }), onClick: () => edit(eq) }, content, icon("pencil", "muted"))
            : h("div", { class: "row" }, content);
        }),
        canWrite && h("button", { type: "button", class: "row row--link row--button row--add", onClick: () => edit(null) }, icon("plus"), h("span", { class: "row__main" }, t("stock.equiv.add")))),
      h("p", { class: "muted small" }, t("stock.equiv.intro")),
    );
  }

  function refresh(next) {
    product = next;
    drawLots();
    drawEquivalences();
  }

  async function submit() {
    replaceChildren(status);
    const thresholdValue = threshold.input.value.trim() ? parseNumber(threshold.input.value) : null;
    const body = {
      name: name.input.value.trim(),
      brand: brand.input.value.trim(),
      category: values.category,
      unit: values.unit,
      location_id: values.location_id,
      threshold: thresholdValue,
      usual: values.usual,
      barcode: barcode.input.value.replace(/\s/g, "") || null,
      photo_id: values.photo_id ?? null,
    };
    let problem = !body.name ? "name_invalid" : threshold.input.value.trim() && !(thresholdValue > 0) ? "threshold_invalid" : null;
    if (body.barcode && !validBarcode(body.barcode)) problem = problem ?? "barcode_invalid";
    if (isNew) {
      const qty = firstQty.input.value.trim() ? parseNumber(firstQty.input.value) : null;
      if (firstQty.input.value.trim() && !(qty > 0)) problem = problem ?? "quantity_invalid";
      body.household_id = context.household.id;
      // Seuls les champs laissés tels qu'ils ont été lus gardent leur provenance.
      const now = { name: body.name, brand: body.brand, unit: body.unit, photo: body.photo_id };
      body.origin = Object.fromEntries(Object.entries(origin).filter(([key]) => now[key] === imported[key]).map(([key, entry]) => [key, entry.confidence]));
      body.lots = qty ? [{ quantity: qty, use_by: firstUseBy.input.value || null, best_before: firstBestBefore.input.value || null, purchased_on: todayIso() }] : [];
    }
    if (problem) {
      replaceChildren(status, h("p", {}, t(`stock.error.${problem}`)));
      status.focus();
      return;
    }
    const saved = await attempt(() => (isNew ? createStockProduct(body) : updateStockProduct(product.id, body)), toast);
    if (!saved) return;
    toast(t(isNew ? "stock.added" : "stock.saved"));
    location.hash = back;
  }

  // Lecture seule : un résumé, sans champs.
  const detailRow = (label, value) => value && h("div", { class: "detail-row" }, h("dt", { class: "muted small" }, label), h("dd", {}, value));
  // « place » et non « location » : ce nom cacherait window.location (retour après l'enregistrement).
  const place = context.locations.find((loc) => loc.id === values.location_id);
  const readOnly = h(
    "dl",
    { class: "card stack stack--sm detail-list" },
    values.photo_id && h("img", { class: "product-photo__img", src: photoUrl(values.photo_id, "thumb"), alt: "" }),
    detailRow(t("stock.brand"), values.brand),
    detailRow(t("stock.barcode"), values.barcode),
    detailRow(t("stock.location"), place ? place.name : t("stock.no_location")),
    detailRow(t("stock.category"), t(`stock.category.${values.category}`)),
    detailRow(t("stock.threshold"), values.threshold != null && quantityText(values.threshold, values.unit)),
    values.usual && detailRow(t("stock.usual"), t("stock.usual.hint")),
  );

  replaceChildren(
    box,
    status,
    !canWrite && h("p", { class: "notice", role: "status" }, h("span", {}, h("strong", {}, t("stock.read_only")), " ", t("stock.read_only.text"))),
    !canWrite && readOnly,
    !canWrite && lotsBox,
    !canWrite && equivBox,
    canWrite && h(
      "div",
      { class: "card stack" },
      scanned && !scanned.found && h("p", { class: "notice notice--warn", role: "status" }, icon("barcode"), h("span", {}, t(scanned.unavailable ? "stock.scan.unavailable" : "stock.scan.unknown"))),
      photoBox,
      withBadge(name, "name"),
      withBadge(brand, "brand"),
      barcode.node,
      labelled(t("stock.location"), chipChoice(t("stock.location"), context.locations.map((loc) => ({ id: loc.id, label: loc.name })), values.location_id, (id) => (values.location_id = id), { optional: true, disabled })),
      labelled(t("stock.category"), chipChoice(t("stock.category"), context.categories.map((id) => ({ id, label: t(`stock.category.${id}`) })), values.category, (id) => (values.category = id), { disabled })),
      labelledBadge("unit", t("stock.unit"), chipChoice(t("stock.unit"), context.units.map((id) => ({ id, label: id ? t(`unit.${id}`) : t("stock.unit.piece") })), values.unit, (id) => {
        values.unit = id;
        forget("unit", id);
      }, { disabled })),
    ),
    canWrite && (isNew
      ? h("section", { class: "card stack", "aria-labelledby": "first-lot" }, h("h2", { class: "card-title", id: "first-lot" }, t("stock.first_lot")), firstQty.node, firstUseBy.node, firstBestBefore.node)
      : lotsBox),
    canWrite && !isNew && equivBox,
    // Un seul produit vers Listo : la quantité qui manque pour revenir au seuil.
    !isNew && listoAvailable(profile) && listoButton(() => [{ name: product.name, quantity: toRebuy(product) }], { profile, toast }, "btn--secondary"),
    canWrite && h(
      "section",
      { class: "card stack", "aria-labelledby": "restock" },
      h("h2", { class: "card-title", id: "restock" }, t("stock.restock")),
      threshold.node,
      h("div", { class: "row row--bare" }, h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("stock.usual")), h("span", { class: "muted small" }, t("stock.usual.hint"))), usual),
    ),
    canWrite && h("button", { type: "button", class: "btn btn--primary btn--block btn--lg", onClick: submit }, t(isNew ? "stock.add.confirm" : "common.save")),
    canWrite && !isNew &&
      h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
        const ok = await confirmAction({ title: t("stock.delete.title", { name: product.name }), text: t("stock.delete.text"), confirm: t("stock.delete"), danger: true });
        if (!ok) return;
        if (await attempt(() => deleteStockProduct(product.id).then(() => true), toast)) {
          toast(t("stock.deleted"));
          location.hash = back;
        }
      } }, t("stock.delete")),
  );
  drawLots();
  drawEquivalences();
  // Arrivée depuis le scanner sur un produit déjà en stock : ajouter un lot tout de suite.
  if (!isNew && canWrite && query.get("lot") === "1") {
    setTimeout(() => addLotSheet(), 0);
  }

  return [
    h(
      "header",
      { class: "page-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, context.household.name), h("h1", { class: "title" }, isNew ? t("stock.add") : product.name)),
    ),
    box,
  ];
}
