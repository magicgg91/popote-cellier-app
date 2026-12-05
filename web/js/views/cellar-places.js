// Emplacements de la cave (pièces, casiers, étagères, cartons) et vue d'un casier :
// toucher une bouteille la sélectionne, toucher une case libre l'y déplace, une case
// occupée échange les deux bouteilles.
import {
  addCellarPlace, deleteCellarPlace, getCellar, getCellarItem, getCellarPlace, getCellarPlaces, swapCellarBottles, updateCellarBottle, updateCellarPlace,
} from "../api.js";
import { attempt, cellarErrorText, itemTitle, levelGauge, levelText, slotText, typeText } from "../cellar-ui.js";
import { segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { confirmAction, sheet, todayIso } from "../recipe-ui.js";
import { bottleBody } from "./cellar.js";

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
    const classes = ["cell", bottle ? (bottle.hidden ? "cell--hidden" : `cell--full cell--${bottle.type === "wine" ? bottle.color || "unknown" : "spirit"}`) : "cell--empty", isSelected && "cell--selected", bottle?.status === "opened" && "cell--opened"].filter(Boolean).join(" ");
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
    return h("button", { type: "button", class: classes, "aria-label": text, "aria-pressed": bottle ? String(Boolean(isSelected)) : null, "data-focus-key": `cell:${row}:${col}`, onClick },
      bottle && !bottle.hidden && h("span", { class: "cell__name" }, bottle.name),
      bottle?.vintage && h("span", { class: "cell__year" }, String(bottle.vintage).slice(-2)));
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

  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    const { place } = data;
    titleNode.textContent = place.name;
    kicker.textContent = place.room;
    document.title = `${place.name} · ${t("app.name")}`;
    const loose = data.bottles.filter((b) => b.slot_row == null && !b.hidden);
    const listRow = (bottle) => {
      const content = [
        h("span", { class: `wine-dot wine-dot--${bottle.type === "wine" ? bottle.color || "unknown" : "spirit"}`, "aria-hidden": "true" }),
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, itemTitle(bottle)), h("span", { class: "muted small" }, [typeText(bottle), bottle.producer, bottle.status === "opened" && t("cellar.bottle.opened")].filter(Boolean).join(" · "))),
        bottle.status === "opened" && bottle.level && levelGauge(bottle.level),
      ];
      if (place.kind === "grid" && canMove()) {
        return h("button", { type: "button", class: `row row--link row--button${bottle.id === selected ? " row--selected" : ""}`, "aria-pressed": String(bottle.id === selected), onClick: () => {
          selected = bottle.id === selected ? null : bottle.id;
          draw();
        } }, content);
      }
      return h("a", { class: "row row--link", href: `#/cave/${bottle.item_id}` }, content, icon("chev-r", "muted"));
    };
    replaceChildren(
      box,
      place.kind === "grid" && [
        h("p", { class: "muted small" }, t(canMove() ? "cellar.place.grid.help" : "cellar.place.grid.help.read")),
        selectionBar(),
        h("div", { class: "casier-scroll" },
          h("div", { class: "casier", style: `--cols: ${place.cols}`, role: "grid", "aria-label": t("cellar.place.grid.label", { name: place.name }) },
            h("span", { class: "casier__corner", "aria-hidden": "true" }),
            Array.from({ length: place.cols }, (_, c) => h("span", { class: "casier__head", "aria-hidden": "true" }, String(c + 1))),
            Array.from({ length: place.rows }, (_, r) => [
              h("span", { class: "casier__head", "aria-hidden": "true" }, String.fromCharCode(65 + r)),
              Array.from({ length: place.cols }, (_, c) => cell(r + 1, c + 1)),
            ]))),
        h("p", { class: "muted small" }, t("cellar.place.grid.count", { n: data.bottles.filter((b) => b.slot_row != null).length, total: place.rows * place.cols })),
      ],
      loose.length > 0 && h("section", { class: "stack stack--sm" },
        h("h2", { class: "section-title" }, place.kind === "grid" ? t("cellar.place.loose", { n: loose.length }) : t("cellar.place.bottles", { n: loose.length })),
        h("div", { class: "group" }, loose.map(listRow))),
      place.kind !== "grid" && loose.length === 0 && h("p", { class: "card empty" }, t("cellar.place.empty")),
    );
    if (focused) box.querySelector(`[data-focus-key="${CSS.escape(focused)}"]`)?.focus();
  }

  draw();
  const rooms = [data.place.room];
  return [
    h(
      "header",
      { class: "page-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, kicker, titleNode),
      data.manage && h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("cellar.place.edit"), onClick: () => placeSheet({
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
