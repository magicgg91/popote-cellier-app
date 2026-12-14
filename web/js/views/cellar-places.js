// Emplacements de la cave (pièces, casiers, étagères, cartons) et vue d'un casier :
// toucher une bouteille la sélectionne, toucher une case libre l'y déplace, une case
// occupée échange les deux bouteilles.
import {
  addCellarPlace, deleteCellarPlace, getCellar, getCellarItem, getCellarPlace, getCellarPlaces, swapCellarBottles, updateCellarBottle, updateCellarPlace,
} from "../api.js";
import { attempt, cellarErrorText, itemRow, itemTile, itemTitle, levelText, slotText } from "../cellar-ui.js";
import { listLevelSheet } from "../cellar-level.js";
import { segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { confirmAction, sheet, todayIso } from "../recipe-ui.js";
import { bottleBody, savedView, saveView } from "./cellar-common.js";

const KINDS = ["grid", "shelf", "box"];

function head(title, back, kicker, ...actions) {
  return h(
    "header",
    { class: "page-head" },
    h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
    h("div", { class: "page-head__text" }, kicker && h("p", { class: "muted small" }, kicker), h("h1", { class: "title" }, title)),
    ...actions,
  );
}

// Ajouter ou modifier un emplacement ; onSaved reçoit la liste à jour.
function placeSheet({ household, place = null, rooms, toast, onSaved }) {
  const value = { kind: place?.kind ?? "grid" };
  const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
  const room = h("input", { class: "field", id: "pl-room", maxlength: "40", autocomplete: "off", list: "pl-rooms", value: place?.room ?? rooms[0] ?? "" });
  const name = h("input", { class: "field", id: "pl-name", maxlength: "40", autocomplete: "off", value: place?.name ?? "" });
  const rows = h("input", { class: "field", id: "pl-rows", inputmode: "numeric", maxlength: "2", value: String(place?.rows ?? 4) });
  const cols = h("input", { class: "field", id: "pl-cols", inputmode: "numeric", maxlength: "2", value: String(place?.cols ?? 6) });
  const size = h("div", { class: "grid-2" },
    h("div", { class: "form-row" }, h("label", { class: "label", for: "pl-rows" }, t("cellar.place.rows")), rows),
    h("div", { class: "form-row" }, h("label", { class: "label", for: "pl-cols" }, t("cellar.place.cols")), cols));
  const kinds = h("div");
  const drawKinds = () => {
    replaceChildren(kinds, segmentedChoice(t("cellar.place.kind"), KINDS.map((id) => ({ id, content: t(`cellar.place.kind.${id}`) })), value.kind, (kind) => {
      value.kind = kind;
      drawKinds();
      size.hidden = kind !== "grid";
      kinds.querySelector('[aria-checked="true"]')?.focus();
    }));
  };
  drawKinds();
  size.hidden = value.kind !== "grid";
  const save = h("button", { type: "submit", class: "btn btn--primary btn--block" }, t("common.save"));
  const form = h(
    "form",
    { class: "stack", novalidate: true },
    status,
    h("div", { class: "form-row" }, h("label", { class: "label", for: "pl-room" }, t("cellar.place.room")), room, h("datalist", { id: "pl-rooms" }, rooms.map((r) => h("option", { value: r })))),
    h("div", { class: "form-row" }, h("label", { class: "label", for: "pl-name" }, t("cellar.place.name")), name),
    h("div", { class: "form-row" }, h("p", { class: "label" }, t("cellar.place.kind")), kinds),
    size,
    save,
    place && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
      const ok = await confirmAction({ title: t("cellar.place.delete.title", { name: place.name }), text: t("cellar.place.delete.text"), confirm: t("cellar.place.delete"), danger: true });
      if (!ok) return;
      const next = await attempt(() => deleteCellarPlace(place.id), toast);
      if (next) {
        dialog.close();
        onSaved(next, true);
      }
    } }, t("cellar.place.delete")),
  );
  const dialog = sheet(t(place ? "cellar.place.edit" : "cellar.place.add"), form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    replaceChildren(status);
    const body = { room: room.value.trim(), name: name.value.trim(), kind: value.kind, rows: null, cols: null, position: place?.position ?? 0 };
    if (value.kind === "grid") {
      body.rows = Number(rows.value);
      body.cols = Number(cols.value);
    }
    save.disabled = true;
    try {
      const next = place ? await updateCellarPlace(place.id, body) : await addCellarPlace({ ...body, household_id: household });
      dialog.close();
      onSaved(next, false);
    } catch (error) {
      replaceChildren(status, h("p", {}, cellarErrorText(error)));
      status.focus();
    } finally {
      save.disabled = false;
    }
  });
  (place ? name : room).focus();
}

export async function cellarPlacesView({ query, toast }) {
  const overview = await getCellar({ household: query.get("foyer"), day: todayIso() });
  if (!overview.household) return [head(t("cellar.places.title"), "#/cave"), h("p", { class: "card empty" }, t("error.notfound"))];
  const household = overview.household;
  let data = await getCellarPlaces(household.id);
  const box = h("div", { class: "stack stack--lg" });
  const back = `#/cave?foyer=${household.id}`;
  const rooms = () => [...new Set(data.places.map((p) => p.room))];

  function draw() {
    const groups = rooms().map((room) => ({ room, places: data.places.filter((p) => p.room === room) }));
    replaceChildren(
      box,
      !data.manage && h("p", { class: "notice", role: "status" }, t(data.access === "write" ? "cellar.places.limited" : "cellar.places.read_only")),
      groups.length === 0 && h("div", { class: "card empty" }, icon("layers", "icon--lg"), h("p", {}, t("cellar.places.empty"))),
      groups.map((group) =>
        h("section", { class: "stack stack--sm" },
          h("h2", { class: "group-name" }, group.room),
          h("div", { class: "group" }, group.places.map((place) =>
            h("a", { class: "row row--link", href: `#/cave/emplacements/${place.id}` },
              h("span", { class: "module-icon module-icon--on" }, icon(place.kind === "grid" ? "grip" : place.kind === "box" ? "basket" : "layers")),
              h("span", { class: "row__main row__main--col" },
                h("span", { class: "row__title" }, place.name),
                h("span", { class: "muted small" }, [
                  place.kind === "grid" ? t("cellar.place.grid.size", { rows: place.rows, cols: place.cols, n: place.rows * place.cols }) : t(`cellar.place.kind.${place.kind}`),
                  t(place.bottles === 1 ? "cellar.count.one" : place.bottles ? "cellar.count.other" : "cellar.count.none", { n: place.bottles }),
                ].join(" · "))),
              icon("chev-r", "muted")))))),
      data.manage && h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => placeSheet({
        household: household.id, rooms: rooms(), toast,
        onSaved: (next) => {
          data = next;
          toast(t("cellar.place.saved"));
          draw();
        },
      }) }, icon("plus"), t("cellar.place.add")),
    );
  }
  draw();
  return [head(t("cellar.places.title"), back, household.name), box];
}

// --- Un emplacement

export async function cellarPlaceView({ params, query, toast }) {
  const id = Number(params[0]);
  let data = await getCellarPlace(id);
  const box = h("div", { class: "stack stack--lg" });
  const titleNode = h("h1", { class: "title" });
  const kicker = h("p", { class: "muted small" });
  // Même vue que la liste de la cave (lignes ou vignettes), même réglage de l'appareil.
  let view = savedView();
  const viewButton = h("button", { type: "button", class: "icon-btn" });
  function drawViewButton() {
    const next = view === "grid" ? "list" : "grid";
    replaceChildren(viewButton, icon(next));
    viewButton.setAttribute("aria-label", t(`cellar.view.${next}`));
  }
  viewButton.addEventListener("click", () => {
    view = view === "grid" ? "list" : "grid";
    saveView(view);
    drawViewButton();
    draw();
  });
  drawViewButton();
  const live = h("p", { class: "visually-hidden", "aria-live": "polite" });
  const back = `#/cave/emplacements?foyer=${data.place.household_id}`;
  // Bouteille sélectionnée (à déplacer) ; venue de la fiche : ?deplacer=<id>.
  let selected = Number(query.get("deplacer")) || null;
  let busy = false;

  const canMove = () => data.access === "write";
  const bottleById = (bottleId) => data.bottles.find((b) => b.id === bottleId);
  const label = (bottle) => (bottle.hidden ? t("cellar.place.hidden") : itemTitle(bottle));

  async function reload(message) {
    data = await getCellarPlace(id);
    if (message) {
      toast(message);
      live.textContent = message;
    }
    draw();
  }

  // Déplacer la bouteille choisie vers une case (libre ou non) ou hors des cases.
  async function moveTo(row, col) {
    if (busy) return;
    const moving = selected;
    const target = data.bottles.find((b) => b.slot_row === row && b.slot_col === col);
    busy = true;
    try {
      if (target && target.id === moving) {
        selected = null;
        draw();
        return;
      }
      if (target?.hidden) {
        toast(t("cellar.error.slot_taken"));
        return;
      }
      if (target) {
        if (await attempt(() => swapCellarBottles(moving, target.id).then(() => true), toast)) {
          selected = null;
          await reload(t("cellar.place.swapped", { slot: slotText(row, col) }));
        }
        return;
      }
      // La bouteille peut venir d'un autre emplacement (depuis sa fiche) : on lit son achat pour ne rien perdre.
      const source = bottleById(moving);
      const itemId = source?.item_id ?? Number(query.get("fiche"));
      const item = itemId ? await attempt(() => getCellarItem(itemId, todayIso()), toast) : null;
      const bottle = item?.bottles.find((b) => b.id === moving);
      if (!bottle) return;
      if (await attempt(() => updateCellarBottle(moving, { ...bottleBody(bottle), place_id: id, slot_row: row, slot_col: col }, todayIso()), toast)) {
        selected = null;
        await reload(t("cellar.place.moved", { slot: slotText(row, col) }));
      }
    } finally {
      busy = false;
    }
  }

  function cell(row, col) {
    const bottle = data.bottles.find((b) => b.slot_row === row && b.slot_col === col);
    const slot = slotText(row, col);
    const isSelected = bottle && bottle.id === selected;
    const classes = ["cell", bottle ? (bottle.hidden ? "cell--hidden" : `cell--full cell--${bottle.type === "wine" ? bottle.color || "unknown" : bottle.type === "beer" ? "beer" : "spirit"}`) : "cell--empty", isSelected && "cell--selected", bottle?.status === "opened" && "cell--opened"].filter(Boolean).join(" ");
    let text = bottle ? t("cellar.place.cell.full", { slot, name: label(bottle) }) : t("cellar.place.cell.empty", { slot });
    if (bottle?.status === "opened" && !bottle.hidden) text += ` · ${bottle.level ? t("cellar.level.aria", { level: levelText(bottle.level) }) : t("cellar.bottle.opened")}`;
    const onClick = () => {
      if (!canMove()) {
        if (bottle && !bottle.hidden) location.hash = `#/cave/${bottle.item_id}`;
        return;
      }
      if (selected) {
        moveTo(row, col);
        return;
      }
      if (bottle && !bottle.hidden) {
        selected = bottle.id;
        draw();
        live.textContent = t("cellar.place.picked", { name: label(bottle), slot });
      }
    };
    // Nom accessible complet dans un texte caché ; le nom et l'année abrégée visibles le doublent
    // (« Case A1 : Cuvée 2018 ») et restent cachés aux lecteurs d'écran.
    return h("button", { type: "button", class: classes, "aria-pressed": bottle ? String(Boolean(isSelected)) : null, "data-focus-key": `cell:${row}:${col}`, onClick },
      h("span", { class: "visually-hidden" }, text),
      bottle && !bottle.hidden && h("span", { class: "cell__name", "aria-hidden": "true" }, bottle.name),
      bottle?.vintage && h("span", { class: "cell__year", "aria-hidden": "true" }, String(bottle.vintage).slice(-2)));
  }

  function selectionBar() {
    if (!selected) return null;
    const bottle = bottleById(selected);
    return h(
      "div",
      { class: "notice selection-bar", role: "status" },
      h("span", { class: "selection-bar__text" }, bottle ? t("cellar.place.move.hint", { name: label(bottle), slot: slotText(bottle.slot_row, bottle.slot_col) || t("cellar.place.no_slot") }) : t("cellar.place.move.incoming")),
      h("span", { class: "selection-bar__actions" },
        bottle && h("a", { class: "btn btn--ghost btn--fit", href: `#/cave/${bottle.item_id}` }, t("cellar.place.open_item")),
        h("button", { type: "button", class: "btn btn--secondary btn--fit", onClick: () => {
          selected = null;
          draw();
        } }, t("common.cancel"))),
    );
  }

  // Bouteilles regroupées par fiche, dans l'ordre des cases : une ligne par vin, comme dans la cave.
  function itemsOf(bottles) {
    const byItem = new Map();
    for (const b of bottles) {
      let item = byItem.get(b.item_id);
      if (!item) {
        item = {
          id: b.item_id, type: b.type, subtype: b.subtype, name: b.name, vintage: b.vintage, producer: b.producer,
          region: b.region, color: b.color, photo_id: b.photo_id, window: b.window, count: 0, open_bottles: [], slots: [], ids: [], bottle: b.id,
        };
        byItem.set(b.item_id, item);
      }
      item.count += 1;
      if (b.status === "opened") item.open_bottles.push({ id: b.id, opened_on: b.opened_on, level: b.level });
      if (b.slot_row != null) item.slots.push(slotText(b.slot_row, b.slot_col));
      item.ids.push(b.id);
    }
    // Jauge de la ligne, comme la liste de la cave : l'entamée la plus ancienne, sinon une pleine.
    for (const item of byItem.values()) {
      const opened = [...item.open_bottles].sort((a, b) => String(a.opened_on).localeCompare(String(b.opened_on)))[0];
      item.gauge = opened
        ? { bottle_id: opened.id, level: opened.level ?? 3, opened: true }
        : { bottle_id: Math.min(...item.ids), level: 4, opened: false };
    }
    return [...byItem.values()];
  }

  const onGauge = (item, gauge) => listLevelSheet(item, gauge, { toast, onChanged: () => reload() });

  function listOf(items, { movable = false } = {}) {
    if (view === "grid" && !movable) return h("div", { class: "cellar-grid" }, items.map((item) => itemTile(item, { showType: true, slots: item.slots, onGauge: canMove() && onGauge })));
    return h("div", { class: "group cellar-list" }, items.map((item) => {
      if (!movable) return itemRow(item, { slots: item.slots, showType: true, onGauge: canMove() && onGauge });
      // Sans case, dans un casier : toucher la ligne choisit la bouteille à ranger.
      return itemRow(item, { showType: true, pressed: item.bottle === selected, onClick: () => {
        selected = item.bottle === selected ? null : item.bottle;
        draw();
      } });
    }));
  }

  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    const { place } = data;
    const shown = data.bottles.filter((b) => !b.hidden);
    titleNode.replaceChildren(place.name, shown.length > 0 ? " " : "", shown.length > 0 ? h("span", { class: "muted small cellar-head__total" }, t(shown.length === 1 ? "cellar.total.one" : "cellar.total.other", { n: shown.length })) : "");
    kicker.textContent = place.room;
    document.title = `${place.name} · ${t("app.name")}`;
    viewButton.hidden = shown.length === 0;
    const inSlots = shown.filter((b) => b.slot_row != null);
    const loose = shown.filter((b) => b.slot_row == null);
    // Une bouteille sans case se range une à une : pas de regroupement par fiche.
    const looseItems = place.kind === "grid" && canMove() ? loose.map((b) => itemsOf([b])[0]) : itemsOf(loose);
    replaceChildren(
      box,
      place.kind === "grid" && [
        h("p", { class: "muted small" }, t(canMove() ? "cellar.place.grid.help" : "cellar.place.grid.help.read")),
        selectionBar(),
        h("div", { class: "casier-scroll" },
          h("div", { class: "casier", style: `--cols: ${place.cols}`, role: "group", "aria-label": t("cellar.place.grid.label", { name: place.name }) },
            h("span", { class: "casier__corner", "aria-hidden": "true" }),
            Array.from({ length: place.cols }, (_, c) => h("span", { class: "casier__head", "aria-hidden": "true" }, String(c + 1))),
            Array.from({ length: place.rows }, (_, r) => [
              h("span", { class: "casier__head", "aria-hidden": "true" }, String.fromCharCode(65 + r)),
              Array.from({ length: place.cols }, (_, c) => cell(r + 1, c + 1)),
            ]))),
        h("p", { class: "muted small" }, t("cellar.place.grid.count", { n: data.bottles.filter((b) => b.slot_row != null).length, total: place.rows * place.cols })),
        inSlots.length > 0 && h("section", { class: "stack stack--sm" },
          h("h2", { class: "group-name" }, t("cellar.place.in_grid", { n: inSlots.length })),
          listOf(itemsOf(inSlots))),
      ],
      loose.length > 0 && h("section", { class: "stack stack--sm" },
        place.kind === "grid" && h("h2", { class: "group-name" }, t("cellar.place.loose", { n: loose.length })),
        listOf(looseItems, { movable: place.kind === "grid" && canMove() })),
      place.kind !== "grid" && loose.length === 0 && h("p", { class: "card empty" }, t("cellar.place.empty")),
    );
    if (focused) box.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  draw();
  const rooms = [data.place.room];
  return [
    h(
      "header",
      { class: "page-head cellar-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, kicker, titleNode),
      viewButton,
      data.manage && h("button", { type: "button", class: "icon-btn", "aria-label": t("cellar.place.edit"), onClick: () => placeSheet({
        household: data.place.household_id, place: data.place, rooms, toast,
        onSaved: async (_next, deleted) => {
          if (deleted) {
            toast(t("cellar.place.deleted"));
            location.hash = back;
            return;
          }
          await reload(t("cellar.place.saved"));
        },
      }) }, icon("pencil")),
    ),
    live,
    box,
  ];
}
