// Personnaliser l'accueil (page des réglages) : ordre, taille, ajout et retrait des tuiles.
// Chaque changement est enregistré aussitôt ; rien n'est effacé des recettes.
import { getTiles, resetTiles, saveTiles } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { TILE_ICONS } from "./home.js";

const MODULE_NAMES = { recipes: "module.recipes", stock: "module.stock" };

export async function homeEditView({ toast }) {
  let { tiles, catalog } = await getTiles();
  let selected = tiles[0]?.id ?? null;
  let saving = Promise.resolve();

  const list = h("ol", { class: "tile-list" });
  const sizeBox = h("div");
  const addBox = h("div");
  const status = h("p", { class: "visually-hidden", "aria-live": "polite" });
  const name = (id) => t(`home.tile.${id}`);
  const spec = (id) => catalog.find((c) => c.id === id);

  function persist() {
    const snapshot = tiles.map((tile) => ({ ...tile }));
    saving = saving.then(async () => {
      try {
        await saveTiles(snapshot);
      } catch {
        toast(t("error.save"));
      }
    });
  }

  function move(from, to) {
    if (to < 0 || to >= tiles.length || from === to) return;
    const [tile] = tiles.splice(from, 1);
    tiles.splice(to, 0, tile);
    status.textContent = t("home.edit.moved", { name: name(tile.id), position: to + 1, total: tiles.length });
    persist();
  }

  // Glisser par la poignée (souris ou doigt) ; flèches haut et bas au clavier.
  function dragHandle(tile, row) {
    const handle = h("button", {
      type: "button",
      class: "icon-btn icon-btn--flat tile-list__handle",
      "aria-label": t("home.edit.move", { name: name(tile.id) }),
      "aria-describedby": "edit-help",
      "data-focus-key": `move:${tile.id}`,
    }, icon("grip"));
    handle.addEventListener("keydown", (event) => {
      const step = { ArrowUp: -1, ArrowDown: 1 }[event.key];
      if (!step) return;
      event.preventDefault();
      const index = tiles.indexOf(tile);
      move(index, index + step);
      draw();
      list.querySelector(`[data-focus-key="move:${tile.id}"]`)?.focus();
    });
    handle.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      row.classList.add("tile-list__row--dragging");
      // Suivi sur toute la fenêtre : déplacer la ligne dans la page ferait perdre une capture du pointeur.
      const onMove = (e) => {
        const others = [...list.children].filter((child) => child !== row);
        const before = others.find((child) => {
          const box = child.getBoundingClientRect();
          return e.clientY < box.top + box.height / 2;
        });
        if (before) {
          if (row.nextElementSibling !== before) list.insertBefore(row, before);
        } else if (list.lastElementChild !== row) list.append(row);
      };
      const onUp = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
        window.removeEventListener("pointercancel", onUp);
        row.classList.remove("tile-list__row--dragging");
        const order = [...list.children].map((child) => child.dataset.tile);
        move(tiles.indexOf(tile), order.indexOf(tile.id));
        selected = tile.id;
        draw();
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
      window.addEventListener("pointercancel", onUp);
    });
    return handle;
  }

  function draw() {
    replaceChildren(
      list,
      tiles.map((tile) => {
        const row = h("li", { class: tile.id === selected ? "tile-list__row tile-list__row--selected" : "tile-list__row", "data-tile": tile.id });
        row.append(
          dragHandle(tile, row),
          h(
            "button",
            {
              type: "button",
              class: "tile-list__name",
              "aria-pressed": String(tile.id === selected),
              "data-focus-key": `select:${tile.id}`,
              onClick: () => {
                selected = tile.id;
                draw();
              },
            },
            h("span", { class: "row__main" }, name(tile.id)),
            h("span", { class: "muted small" }, t(`home.size.${tile.size}`)),
          ),
          h("button", {
            type: "button",
            class: "icon-btn icon-btn--flat",
            "aria-label": t("home.edit.remove", { name: name(tile.id) }),
            onClick: () => {
              const index = tiles.indexOf(tile);
              tiles.splice(index, 1);
              if (selected === tile.id) selected = tiles[Math.min(index, tiles.length - 1)]?.id ?? null;
              status.textContent = t("home.edit.removed", { name: name(tile.id) });
              persist();
              draw();
            },
          }, icon("close")),
        );
        return row;
      }),
    );
    if (!tiles.length) list.append(h("li", { class: "muted small" }, t("home.edit.none")));

    // Taille de la tuile choisie.
    const current = tiles.find((tile) => tile.id === selected);
    const sizes = current ? spec(current.id)?.sizes ?? [] : [];
    replaceChildren(
      sizeBox,
      sizes.length > 1 &&
        h(
          "section",
          { class: "card stack stack--sm" },
          h("h2", { class: "section-title" }, t("home.edit.size", { name: name(current.id) })),
          h(
            "div",
            { class: "segmented", role: "radiogroup", "aria-label": t("home.edit.size", { name: name(current.id) }) },
            sizes.map((size) =>
              h("button", {
                type: "button",
                role: "radio",
                "aria-checked": String(current.size === size),
                "data-focus-key": `size:${size}`,
                onClick: () => {
                  current.size = size;
                  persist();
                  draw();
                },
              }, t(`home.size.${size}`)),
            ),
          ),
        ),
    );

    // Tuiles qu'on peut ajouter, par module.
    const missing = catalog.filter((c) => !tiles.some((tile) => tile.id === c.id));
    const modules = [...new Set(missing.map((c) => c.module))];
    replaceChildren(
      addBox,
      h("h2", { class: "card-title" }, t("home.edit.add")),
      missing.length === 0 && h("p", { class: "muted small" }, t("home.edit.all")),
      modules.map((module) => [
        h("p", { class: "section-title" }, t(MODULE_NAMES[module] ?? `module.${module}`)),
        h(
          "div",
          { class: "stack stack--sm" },
          missing
            .filter((c) => c.module === module)
            .map((c) =>
              h("button", {
                type: "button",
                class: "add-tile",
                onClick: () => {
                  tiles.push({ id: c.id, size: c.default });
                  selected = c.id;
                  status.textContent = t("home.edit.added", { name: name(c.id) });
                  persist();
                  draw();
                },
              }, icon(TILE_ICONS[c.id] ?? "plus"), h("span", { class: "row__main" }, name(c.id)), icon("plus", "icon--sm")),
            ),
        ),
      ]),
      h("p", { class: "section-title sheet__gap" }, t("home.edit.later.title")),
      h("p", { class: "muted small" }, t("home.edit.later")),
    );
  }

  async function reset() {
    await saving;
    try {
      ({ tiles, catalog } = await resetTiles());
      selected = tiles[0]?.id ?? null;
      status.textContent = t("home.edit.reset.done");
      draw();
    } catch {
      toast(t("error.save"));
    }
  }

  // Quitter la page attend le dernier enregistrement, pour retrouver l'accueil à jour.
  const leaveTo = (target) => async (event) => {
    event.preventDefault();
    await saving;
    location.hash = target;
  };

  draw();
  return [
    h(
      "header",
      { class: "page-head" },
      h("a", { class: "icon-btn icon-btn--flat", href: "#/reglages", "aria-label": t("settings.back"), onClick: leaveTo("#/reglages") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, t("settings.title")), h("h1", { class: "title" }, t("home.edit"))),
      h("a", { class: "btn btn--secondary btn--compact", href: "#/", onClick: leaveTo("#/") }, t("home.edit.view")),
    ),
    h("p", { class: "muted small", id: "edit-help", style: "margin-bottom: 12px" }, t("home.edit.help")),
    status,
    h("div", { class: "stack" }, list, sizeBox, h("section", { class: "stack stack--sm" }, addBox), h("button", { type: "button", class: "btn btn--ghost align-center", onClick: reset }, icon("reset", "icon--sm"), t("home.edit.reset"))),
  ];
}
