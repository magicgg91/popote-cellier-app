// Cave : éléments partagés par la liste, la fiche, les emplacements et l'ajout
// (en-tête, foyer, éditeur de bouteilles, achat).
import { createHousehold, getCellarPlace } from "../api.js";
import { attempt, number, parseNumber, placeText, slotText, volumeText } from "../cellar-ui.js";
import { pickerField, segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { attachMenu, householdItems } from "../menu.js";
import { t } from "../i18n.js";
import { formatDay, sheet, starRating, todayIso } from "../recipe-ui.js";

const dayText = (iso) => formatDay(iso, { day: "numeric", month: "short", year: "numeric" });

export function head(title, back, kicker, ...actions) {
  return h(
    "header",
    { class: "page-head" },
    back && h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, kicker && h("p", { class: "muted small" }, kicker), h("h1", { class: "title" }, title)),
    ...actions,
  );
}

// « kicker » : petit, au-dessus du titre de la page.
export function householdButton(data, household, base, variant = null) {
  const kicker = variant === "kicker";
  const size = kicker ? "icon--xs" : "icon--sm";
  if (data.households.length <= 1) {
    return h("span", { class: kicker ? "household-kicker" : "household-switch household-switch--static" }, icon("home", size), household.name);
  }
  const button = h(
    "button",
    { type: "button", class: kicker ? "household-kicker household-kicker--button" : "household-switch", "aria-label": t("stock.household.current", { name: household.name }) },
    icon("home", size), household.name, icon("chev-d", size),
  );
  const link = (id) => `${base}${base.includes("?") ? "&" : "?"}foyer=${id}`;
  return attachMenu(button, { label: t("stock.household.choose"), items: householdItems(data.households, household.id, { link, manage: true }) });
}

// Aucun foyer lisible : en créer un, ou en rejoindre un.
export function noHousehold(data, profile, toast, rerender) {
  const firstName = (profile.user.name || "").split(" ")[0];
  return h(
    "div",
    { class: "card empty" },
    icon("wine", "icon--lg"),
    h("p", {}, t(data.households.length ? "cellar.no_access" : "cellar.no_household")),
    h("button", { type: "button", class: "btn btn--primary", onClick: async () => {
      if (await attempt(() => createHousehold(t("stock.household.default", { name: firstName || profile.user.name })), toast)) rerender();
    } }, icon("plus"), t("stock.household.create")),
    h("a", { class: "btn btn--secondary", href: "#/reglages/foyers" }, t("stock.household.join")),
  );
}

// Vue de la liste, gardée sur l'appareil : lignes (avec la photo) ou vignettes.
const VIEW_KEY = "popote.cellar.view";

export function savedView() {
  try {
    const view = localStorage.getItem(VIEW_KEY);
    return ["grid", "cards"].includes(view) ? view : "list";
  } catch {
    return "list";
  }
}

export function saveView(view) {
  try {
    localStorage.setItem(VIEW_KEY, view);
  } catch {
    // Sans stockage, la vue revient en liste à la prochaine visite.
  }
}

// --- Bouteilles : ajout, sortie, déplacement

// Premières cases libres d'une grille, ligne par ligne.
export async function freeSlots(placeId, count) {
  const data = await getCellarPlace(placeId);
  const { rows, cols } = data.place;
  const taken = new Set(data.bottles.filter((b) => b.slot_row != null).map((b) => `${b.slot_row}:${b.slot_col}`));
  const free = [];
  for (let row = 1; row <= rows && free.length < count; row += 1) {
    for (let col = 1; col <= cols && free.length < count; col += 1) {
      if (!taken.has(`${row}:${col}`)) free.push([row, col]);
    }
  }
  return free;
}

// Emplacement et nombre de bouteilles, avec achat. Partagé avec l'ajout d'une fiche.
// Renvoie { node, read() } ; read() donne la liste des bouteilles ou un code d'erreur.
// Contenances proposées : bouteilles de vin et de spiritueux, ou bières (bouteilles et canettes).
const VOLUMES = [375, 500, 700, 750, 1500];
const BEER_VOLUMES = [250, 330, 375, 440, 500, 750];

// Date limite d'une bière (« À boire avant »), facultative.
export function bestBeforeField(id, initial = null) {
  const input = h("input", { class: "field", id, type: "date", value: initial ?? "" });
  const node = h("div", { class: "form-row" }, h("label", { class: "label", for: id }, t("cellar.bottle.best_before")), pickerField(input));
  return { node, read: () => input.value || null };
}

// type : celui de la fiche (contenances et date limite d'une bière) ; setType le change.
// found : contenances trouvées en ligne pour cette bouteille, toujours proposées.
export function bottlesEditor(places, { count = 1, volume = null, found = [], limited = false, type = null } = {}) {
  const value = { count, place: places.length === 1 ? places[0].id : null, volume, type };
  const counter = h("span", { class: "stepper__value", "aria-live": "polite" });
  const slotsInfo = h("p", { class: "muted small", "aria-live": "polite" });
  const step = (delta) => {
    value.count = Math.max(1, Math.min(120, value.count + delta));
    counter.textContent = String(value.count);
    describe();
  };
  const stepper = h(
    "div",
    { class: "stepper", role: "group", "aria-label": t("cellar.bottles.count") },
    h("button", { type: "button", class: "stepper__btn", "aria-label": t("cellar.bottles.less"), onClick: () => step(-1) }, icon("minus")),
    counter,
    h("button", { type: "button", class: "stepper__btn", "aria-label": t("cellar.bottles.more"), onClick: () => step(1) }, icon("plus")),
  );
  counter.textContent = String(value.count);
  const placeChoice = h("div", { class: "filter-row filter-row--wrap", role: "radiogroup", "aria-label": t("cellar.place") });
  function drawPlaces() {
    replaceChildren(
      placeChoice,
      places.map((place) =>
        h("button", {
          type: "button", role: "radio", class: "filter-chip filter-chip--tap", "aria-checked": String(value.place === place.id),
          onClick: () => {
            value.place = value.place === place.id && !limited ? null : place.id;
            drawPlaces();
            describe();
          },
        }, placeText(place)),
      ),
    );
  }
  const describe = () => {
    const place = places.find((p) => p.id === value.place);
    slotsInfo.textContent = place?.kind === "grid" ? t("cellar.bottles.slots.auto") : "";
  };
  const volumeChoice = h("div", { class: "filter-row filter-row--wrap", role: "radiogroup", "aria-label": t("cellar.bottle.volume") });
  const bestBefore = bestBeforeField("b-best-before");
  function drawVolumes() {
    const volumes = value.type === "beer" ? BEER_VOLUMES : VOLUMES;
    bestBefore.node.hidden = value.type !== "beer";
    const list = [...new Set([...volumes, ...found, value.volume].filter(Boolean))].sort((a, b) => a - b);
    replaceChildren(volumeChoice, list.map((ml) => h("button", {
      type: "button", role: "radio", class: "filter-chip filter-chip--tap", "aria-checked": String(value.volume === ml),
      onClick: () => {
        value.volume = value.volume === ml ? null : ml;
        drawVolumes();
      },
    }, volumeText(ml))));
  }
  const purchase = purchaseFields();
  drawPlaces();
  drawVolumes();
  describe();
  const node = h(
    "div",
    { class: "stack" },
    h("div", { class: "row row--bare" }, h("span", { class: "row__main row__title" }, t("cellar.bottles.count")), stepper),
    places.length > 0
      ? h("div", { class: "form-row" }, h("p", { class: "label" }, t("cellar.place")), placeChoice, slotsInfo)
      : h("p", { class: "muted small" }, t("cellar.place.none.hint")),
    h("div", { class: "form-row" }, h("p", { class: "label" }, t("cellar.bottle.volume")), volumeChoice,
      found.length > 1 && h("p", { class: "muted small" }, t("cellar.bottles.found_volumes", { list: found.map(volumeText).join(t("cellar.lookup.and")) }))),
    bestBefore.node,
    purchase.node,
  );

  async function read() {
    const bought = purchase.read();
    if (bought.error) return bought;
    if (limited && !value.place) return { error: "place_required" };
    const place = places.find((p) => p.id === value.place);
    const slots = place?.kind === "grid" ? await freeSlots(place.id, value.count).catch(() => []) : [];
    const bottles = Array.from({ length: value.count }, (_, index) => ({
      place_id: value.place,
      slot_row: slots[index]?.[0] ?? null,
      slot_col: slots[index]?.[1] ?? null,
      volume_ml: value.volume,
      best_before: value.type === "beer" ? bestBefore.read() : null,
      ...bought,
    }));
    return { bottles };
  }
  // Type changé dans le formulaire : une contenance qui n'est plus proposée est oubliée.
  function setType(next) {
    if (next === value.type) return;
    const before = value.type === "beer";
    value.type = next;
    if (before !== (next === "beer")) value.volume = null;
    drawVolumes();
  }
  return { node, read, setType };
}

// Provenance d'une bouteille : achetée (prix, date et lieu d'achat) ou offerte (date de
// réception, « offerte par » facultatif). read() renvoie les champs de l'API, ou { error }.
export function purchaseFields(initial = null) {
  let gift = Boolean(initial?.gift);
  const input = (id, attrs) => h("input", { class: "field", id, autocomplete: "off", ...attrs });
  const price = input("b-price", { inputmode: "decimal", placeholder: "0", value: initial?.price != null ? String(initial.price).replace(".", ",") : "" });
  const date = input("b-date", { type: "date", max: todayIso(), value: initial ? initial.purchased_on ?? "" : todayIso() });
  const where = input("b-where", { maxlength: "120", value: initial?.purchased_at ?? "" });
  const from = input("b-from", { maxlength: "120", value: initial?.gift_from ?? "" });
  const row = (id, label, control) => h("div", { class: "form-row" }, h("label", { class: "label", for: id }, label), control);
  const dateLabel = h("label", { class: "label", for: "b-date" });
  const priceRow = row("b-price", t("cellar.bottle.price"), price);
  const dates = h("div", {}, priceRow, h("div", { class: "form-row" }, dateLabel, pickerField(date)));
  const whereRow = row("b-where", t("cellar.bottle.purchased_at"), where);
  const fromRow = row("b-from", t("cellar.bottle.gift_from"), from);
  const choice = h("div", { class: "form-row" });
  function draw() {
    const focused = choice.contains(document.activeElement);
    replaceChildren(choice, h("p", { class: "label" }, t("cellar.bottle.origin")), segmentedChoice(
      t("cellar.bottle.origin"),
      ["bought", "gift"].map((id) => ({ id, content: t(`cellar.bottle.origin.${id}`) })),
      gift ? "gift" : "bought",
      (id) => {
        gift = id === "gift";
        draw();
      },
    ));
    if (focused) choice.querySelector('[aria-checked="true"]')?.focus();
    priceRow.hidden = gift;
    whereRow.hidden = gift;
    fromRow.hidden = !gift;
    dates.className = gift ? "stack" : "grid-2";
    dateLabel.textContent = t(gift ? "cellar.bottle.received_on" : "cellar.bottle.purchased_on");
  }
  draw();
  const node = h("div", { class: "stack" }, choice, dates, whereRow, fromRow);
  function read() {
    if (gift) return { gift: true, gift_from: from.value.trim(), price: null, purchased_on: date.value || null, purchased_at: "" };
    const amount = parseNumber(price.value);
    if (Number.isNaN(amount) || amount < 0) return { error: "price_invalid" };
    return { gift: false, gift_from: "", price: amount, purchased_on: date.value || null, purchased_at: where.value.trim() };
  }
  return { node, read };
}

export function bottleLine(bottle) {
  const where = [placeText(bottle.place), slotText(bottle.slot_row, bottle.slot_col)].filter(Boolean).join(" · ");
  const origin = bottle.gift
    ? [bottle.gift_from ? t("cellar.bottle.gift.from", { name: bottle.gift_from }) : t("cellar.bottle.gift"), bottle.purchased_on && t("cellar.bottle.received", { date: dayText(bottle.purchased_on) })]
    : [bottle.price != null && t("cellar.bottle.price.value", { price: number(bottle.price, 2) }), bottle.purchased_on && t("cellar.bottle.bought", { date: dayText(bottle.purchased_on) })];
  const before = bottle.best_before && t("cellar.bottle.best_before.value", { date: dayText(bottle.best_before) });
  const extra = [volumeText(bottle.volume_ml), before, ...origin].filter(Boolean).join(" · ");
  return { where: bottle.place_id ? where : t("cellar.place.none"), extra };
}

// Corps complet d'une bouteille pour PUT /bottles/{id} (déplacer garde l'achat).
export function bottleBody(bottle) {
  return {
    place_id: bottle.place_id ?? null,
    slot_row: bottle.slot_row ?? null,
    slot_col: bottle.slot_col ?? null,
    volume_ml: bottle.volume_ml ?? null,
    price: bottle.price ?? null,
    purchased_on: bottle.purchased_on ?? null,
    purchased_at: bottle.purchased_at ?? "",
    gift: Boolean(bottle.gift),
    gift_from: bottle.gift_from ?? "",
    barcode: bottle.barcode ?? null,
    best_before: bottle.best_before ?? null,
  };
}

// Champs d'une dégustation : note, commentaire, où, avec qui, date. `prefix` rend les id uniques.
// read() rend le corps envoyé au serveur ; empty() : rien de saisi (ni note, ni texte, ni prénom).
export function tastingFields(prefix, tasting = null) {
  let rating = tasting?.rating ?? null;
  const id = (name) => `${prefix}-${name}`;
  const comment = h("textarea", { class: "field", id: id("comment"), rows: "3", maxlength: "5000" });
  comment.value = tasting?.comment ?? "";
  const place = h("input", { class: "field", id: id("place"), autocomplete: "off", maxlength: "120", placeholder: t("cellar.tasting.place.placeholder"), value: tasting?.place ?? "" });
  const guests = h("input", { class: "field", id: id("guests"), autocomplete: "off", maxlength: "600", value: (tasting?.guests ?? []).join(", ") });
  const date = h("input", { class: "field", id: id("date"), type: "date", value: tasting?.tasted_on ?? todayIso(), max: todayIso() });
  const row = (name, label, field, hint = null) =>
    h("div", { class: "form-row" }, h("label", { class: "label", for: id(name) }, label), field, hint && h("p", { class: "muted small field-hint" }, hint));
  const nodes = [
    h("div", { class: "form-row" }, h("p", { class: "label" }, t("cellar.tasting.rating")), starRating(rating, (value) => (rating = value), { label: t("cellar.tasting.rating") })),
    row("comment", t("cellar.tasting.comment"), comment),
    row("place", t("cellar.tasting.place"), place),
    row("guests", t("cellar.tasting.guests"), guests, t("cellar.tasting.guests.hint")),
    row("date", t("cellar.tasting.date"), pickerField(date)),
  ];
  const people = () => guests.value.split(",").map((g) => g.trim()).filter(Boolean);
  return {
    nodes,
    read: () => ({ rating, comment: comment.value.trim(), place: place.value.trim(), guests: people(), tasted_on: date.value || null }),
    empty: () => !rating && !comment.value.trim() && !place.value.trim() && !people().length,
  };
}
