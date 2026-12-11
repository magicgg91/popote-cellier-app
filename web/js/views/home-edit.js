// Personnaliser l'accueil (page des réglages), sur le modèle de Listo : aperçu, ordre par la poignée,
// une feuille par tuile pour sa largeur et son contenu, un interrupteur pour l'afficher ou la masquer.
// Chaque changement est enregistré aussitôt ; rien n'est effacé des recettes.
import { getTiles, listoShoppingLists, resetTiles, saveTiles } from "../api.js";
import { choiceList, segmentedChoice } from "../components.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { sheet } from "../recipe-ui.js";
import { TILE_ICONS } from "./home.js";

export async function homeEditView({ toast }) {
  let { tiles, catalog } = await getTiles();
  // Tuiles « Courses » (Listo) : les listes de courses, lues une fois ; null si Listo ne répond pas.
  const isShopping = (id) => id.startsWith("shopping_");
  const shopping = catalog.some((c) => isShopping(c.id)) ? await listoShoppingLists().catch(() => null) : null;
  const listName = (content) => {
    if (!content) return t("home.shopping.default");
    return shopping?.lists.find((entry) => entry.id === content)?.name ?? t("home.shopping.unknown");
  };
  let saving = Promise.resolve();

  const preview = h("div", { class: "home-preview", "aria-hidden": "true" });
  const list = h("ol", { class: "tile-list" });
  const others = h("section", { class: "stack stack--sm" });
  const status = h("p", { class: "visually-hidden", "aria-live": "polite" });
  const name = (id) => t(isShopping(id) ? "home.tile.shopping" : `home.tile.${id}`);
  const spec = (id) => catalog.find((c) => c.id === id);
  const contentsOf = (id) => spec(id)?.contents ?? [];
  const WIDTHS = ["half", "full"];
  // « 3 recettes », « 6 produits », ou le nom du contenu (Photo en grand, Compacte).
  const contentText = (id, content) =>
    /^\d+$/.test(content) ? t(id.startsWith("stock_") ? "home.content.products" : id.startsWith("cellar_") ? "home.content.entries" : "home.content.recipes", { n: Number(content) }) : t(`home.content.${content}`);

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
        draw();
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
      window.addEventListener("pointercancel", onUp);
    });
    return handle;
  }

  // Feuille d'une tuile, comme la fiche d'une tuile dans Listo : sa largeur, puis son contenu s'il se choisit.
  function tileSheet(tile) {
    const box = h("div", { class: "stack stack--sm" });
    const choice = (key, values, text, field) =>
      segmentedChoice(
        t(key),
        values.map((value) => ({ id: value, content: text(value) })),
        tile[field],
        (value) => {
          if (value === tile[field]) return;
          tile[field] = value;
          persist();
          drawChoices();
          box.querySelector(`[data-group="${field}"] [data-value="${value}"]`)?.focus();
          draw();
        },
      );
    const drawChoices = () =>
      replaceChildren(
        box,
        h("p", { class: "section-title" }, t("home.width")),
        h("div", { "data-group": "width" }, choice("home.width", WIDTHS, (w) => t(`home.width.${w}`), "width")),
        isShopping(tile.id) && [h("p", { class: "section-title" }, t("home.shopping.list")), listChoice(), h("p", { class: "muted small" }, t("home.shopping.help"))],
        contentsOf(tile.id).length > 0 && [
          h("p", { class: "section-title" }, t("home.content")),
          h("div", { "data-group": "content" }, choice("home.content", contentsOf(tile.id), (c) => contentText(tile.id, c), "content")),
        ],
      );
    // Liste de la tuile « Courses » : celle des derniers envois (par défaut), ou une liste précise.
    function listChoice() {
      if (!shopping) return h("p", { class: "muted small" }, t("home.shopping.lists_error"));
      const fallback = shopping.lists.find((entry) => entry.id === shopping.default);
      const items = [
        { id: "", title: t("home.shopping.default"), detail: fallback && t("home.shopping.default.now", { name: fallback.name }) },
        ...shopping.lists.map((entry) => ({ id: entry.id, title: entry.name, detail: t("home.shopping.count", { n: entry.to_buy }) })),
      ];
      return h("div", { "data-group": "list" }, choiceList(t("home.shopping.list"), items, tile.content, (value) => {
        if (value === tile.content) return;
        tile.content = value;
        persist();
        drawChoices();
        box.querySelector(`[data-group="list"] [data-value="${value}"]`)?.focus();
        draw();
      }));
    }
    drawChoices();
    const dialog = sheet(t("home.edit.tile", { name: name(tile.id) }), box);
    // La liste a été redessinée : le focus revient sur la tuile.
    dialog.addEventListener("close", () => root.querySelector(`[data-focus-key="open:${tile.id}"]`)?.focus());
  }

  // Afficher ou masquer une tuile ; masquer n'efface rien des recettes ni du stock.
  function toggle(id, shown) {
    return h("button", {
      type: "button",
      role: "switch",
      class: "switch",
      "aria-checked": String(shown),
      "aria-label": t("home.edit.show", { name: name(id) }),
      "data-focus-key": `show:${id}`,
      onClick: () => {
        if (shown) {
          tiles.splice(tiles.findIndex((tile) => tile.id === id), 1);
          status.textContent = t("home.edit.hidden", { name: name(id) });
        } else {
          const tile = { ...spec(id).default };
          // Une tuile « Courses » de plus : la première liste qu'aucune autre tuile ne montre.
          if (isShopping(id) && shopping) {
            const used = new Set(tiles.filter((other) => isShopping(other.id)).map((other) => other.content || shopping.default));
            tile.content = used.size ? shopping.lists.find((entry) => !used.has(entry.id))?.id ?? "" : "";
          }
          tiles.push(tile);
          status.textContent = t("home.edit.added", { name: name(id) });
        }
        persist();
        draw();
      },
    });
  }

  // Nom de la tuile et, pour une tuile affichée, « Moitié · 3 recettes ».
  function label(id, tile) {
    const content = tile && (isShopping(id) ? listName(tile.content) : tile.content && contentText(id, tile.content));
    const summary = tile && [t(`home.width.${tile.width}`), content].filter(Boolean).join(" · ");
    return h(
      "span",
      { class: "row__main row__main--col" },
      h("span", { class: "row__title" }, name(id)),
      summary && h("span", { class: "small tile-list__size" }, summary),
    );
  }

  function draw() {
    const focused = root.contains(document.activeElement) ? document.activeElement.dataset.focusKey : null;

    replaceChildren(
      preview,
      tiles.map((tile) =>
        h("div", { class: `home-preview__tile home-preview__tile--${tile.width}` }, icon(TILE_ICONS[tile.id] ?? "plus", "icon--sm"), h("span", {}, name(tile.id))),
      ),
    );
    if (!tiles.length) preview.append(h("p", { class: "muted small" }, t("home.edit.none")));

    replaceChildren(
      list,
      tiles.map((tile) => {
        const row = h("li", { class: "tile-list__row", "data-tile": tile.id });
        row.append(
          dragHandle(tile, row),
          h(
            "button",
            { type: "button", class: "tile-list__name", "data-focus-key": `open:${tile.id}`, onClick: () => tileSheet(tile) },
            label(tile.id, tile),
            icon("chev-r", "muted"),
          ),
          toggle(tile.id, true),
        );
        return row;
      }),
    );
    if (!tiles.length) list.append(h("li", { class: "muted small" }, t("home.edit.none")));

    // Tuiles « Courses » : seule la prochaine place libre est proposée.
    const hidden = catalog
      .filter((c) => !tiles.some((tile) => tile.id === c.id))
      .filter((c, index, all) => !isShopping(c.id) || all.findIndex((other) => isShopping(other.id)) === index);
    replaceChildren(
      others,
      hidden.length > 0 && [
        h("h2", { class: "section-title" }, t("home.edit.others")),
        h(
          "ul",
          { class: "tile-list" },
          hidden.map((c) =>
            h(
              "li",
              { class: "tile-list__row tile-list__row--off" },
              h("span", { class: "tile-list__icon" }, icon(TILE_ICONS[c.id] ?? "plus")),
              h("span", { class: "tile-list__name" }, label(c.id, null)),
              toggle(c.id, false),
            ),
          ),
        ),
      ],
    );

    if (focused) root.querySelector(`[data-focus-key="${focused}"]`)?.focus();
  }

  async function reset() {
    await saving;
    try {
      ({ tiles, catalog } = await resetTiles());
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

  const root = h(
    "div",
    { class: "stack" },
    h("section", { class: "stack stack--sm" }, h("h2", { class: "section-title" }, t("home.edit.preview")), h("div", { class: "card" }, preview)),
    h("section", { class: "stack stack--sm" }, h("h2", { class: "section-title" }, t("home.edit.shown")), list),
    others,
    h("button", { type: "button", class: "btn btn--ghost align-center", onClick: reset }, icon("reset", "icon--sm"), t("home.edit.reset")),
  );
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
    root,
  ];
}
