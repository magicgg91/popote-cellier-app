// Cave : fiche d'un vin ou d'un spiritueux (bouteilles, sorties, avis, dégustations).
import { editTranslation, translatedItem, translationMenuItems, translationNote, translationState } from "../translation.js";
import { addCellarBottles, addCellarTasting, applyWine, deleteCellarBottle, deleteCellarItem, deleteCellarTasting, getCellarItem, restoreCellarBottle, reviewCellarItem, setCellarBottleLevel, setCellarRebuy, takeOutCellarBottle, updateCellarBottle, updateCellarTasting } from "../api.js";
import { levelChoices } from "../cellar-level.js";
import { attempt, beerColorDot, beerColorText, beforeText, categoryText, fieldOriginPill, itemDot, itemTitle, levelGauge, levelText, number, placeText, sourceLine, styleText, typeText, volumeText, windowBadge, windowYears } from "../cellar-ui.js";
import { photoButton, segmentedChoice } from "../components.js";
import { h, icon, replaceChildren, safeHref } from "../dom.js";
import { t, tn } from "../i18n.js";
import { wasQueued } from "../offline.js";
import { confirmAction, formatDay, sheet, starIcons, starRating, todayIso } from "../recipe-ui.js";
import { actionMenu, attachMenu } from "../menu.js";
import { shareControls } from "../share.js";
import { bestBeforeField, bottleBody, bottleLine, bottlesEditor, freeSlots, purchaseFields, tastingFields } from "./cellar-common.js";
import { grapeMindsSheet } from "./cellar-grapeminds.js";
import { completeSheet, lookupSearch, siteOfUrl, siteUpdateSheet } from "./cellar-sites.js";

const FLAVORS = ["sweetness", "acidity", "tannins", "alcohol", "body", "finish"];
const dayText = (iso) => formatDay(iso, { day: "numeric", month: "short", year: "numeric" });
const shortDay = (iso) => formatDay(iso, { day: "numeric", month: "short" });
const FLAGS = ["non_chill_filtered", "natural_color", "limited_edition"];

export async function cellarItemView({ params, query, profile, toast, rerender }) {
  const id = Number(params[0]);
  let item = await getCellarItem(id, todayIso());
  // Fiche écrite dans l'autre langue : description et notes traduites, si une traduction existe
  // (« Voir l'original » au menu). Les autres champs (et les mises à jour) gardent l'original.
  let translation = translationState("cellar", item);
  const shownDetails = () => translatedItem(item, translation).details;
  const translationContext = { toast, rerender };
  const box = h("div", { class: "item-layout" });
  const back = `#/cave?foyer=${item.household.id}`;
  const titleNode = h("h1", { class: "title" });
  // Onglet Recettes, seulement avec le module Recettes, chargé une fois pour la fiche :
  // un vin, les plats qui le prennent puis « À cuisiner avec » (accords) ; un spiritueux,
  // les cocktails qui le prennent.
  const recipesEnabled = profile.modules.some((module) => module.id === "recipes" && module.enabled);
  const cookBox = h("div", { class: "pairing-box stack stack--lg" });
  let cookTotal = 0;
  if (recipesEnabled) {
    import("./pairing.js").then(({ bottleUsesSection, wineRecipesSection }) => {
      const loaded = (total) => {
        cookTotal += total;
        if (total) draw();
      };
      replaceChildren(cookBox, bottleUsesSection(id, { onLoad: loaded }), item.type === "wine" && wineRecipesSection(id, { title: true, onLoad: loaded }));
    }).catch(() => {});
  }

  const refresh = (next) => {
    item = next;
    translation = translationState("cellar", item);
    draw();
  };
  const act = async (action, message) => {
    const next = await attempt(action, toast);
    if (next) {
      // Sans réseau : la modification est notée sur le téléphone et partira plus tard.
      if (wasQueued(next)) toast(t("offline.queued"));
      else if (message) toast(message);
      refresh(next);
    }
    return next;
  };

  function outSheet(bottle, { finished = false } = {}) {
    let status = "drunk";
    const box2 = h("div", { class: "stack" });
    const fields = tastingFields("out");
    const tasting = h(
      "section",
      { class: "stack stack--sm", "aria-labelledby": "out-tasting" },
      h("h3", { class: "card-title", id: "out-tasting" }, t("cellar.tasting.optional")),
      fields.nodes,
    );
    const save = h("button", { type: "button", class: "btn btn--primary btn--block" }, t(finished ? "cellar.finished.confirm" : "cellar.out.confirm"));
    // Dernière bouteille de la fiche : « À racheter » proposé, décoché (un choix de la personne).
    const last = !item.rebuy_at && item.bottles.filter((b) => ["cellar", "opened"].includes(b.status)).length === 1;
    let rebuy = false;
    const rebuyBox = h("button", {
      type: "button", role: "checkbox", class: "pick-box", "aria-checked": "false", "aria-labelledby": "out-rebuy", "aria-describedby": "out-rebuy-hint",
      onClick: () => {
        rebuy = !rebuy;
        rebuyBox.setAttribute("aria-checked", String(rebuy));
        rebuyRow.classList.toggle("pick-row--off", !rebuy);
      },
    }, icon("check", "icon--sm"));
    const rebuyRow = last && h("div", { class: "pick-row pick-row--off" }, rebuyBox,
      h("span", { class: "row__main row__main--col" },
        h("span", { class: "row__title", id: "out-rebuy" }, t("cellar.rebuy.on")),
        h("span", { class: "muted small", id: "out-rebuy-hint" }, t("cellar.rebuy.last"))));
    replaceChildren(
      box2,
      !finished && segmentedChoice(t("cellar.out.status"), ["drunk", "gifted", "broken"].map((id2) => ({ id: id2, content: t(`cellar.status.${id2}`) })), status, (next) => {
        status = next;
        box2.querySelectorAll('[role="radio"]').forEach((button) => {
          const on = button.dataset.value === next;
          button.setAttribute("aria-checked", String(on));
          button.tabIndex = on ? 0 : -1;
        });
        tasting.hidden = next !== "drunk";
      }),
      tasting,
      rebuyRow,
      save,
    );
    const dialog = sheet(t(finished ? "cellar.finished.title" : "cellar.out.title", { name: itemTitle(item) }), box2);
    save.addEventListener("click", async () => {
      save.disabled = true;
      const body = { status, rebuy };
      if (status === "drunk" && !fields.empty()) body.tasting = fields.read();
      const next = await act(() => takeOutCellarBottle(bottle.id, body, todayIso()), t(finished ? "cellar.finished.done" : `cellar.out.done.${status}`));
      save.disabled = false;
      if (next) dialog.close();
    });
  }

  function moveSheet(bottle) {
    const choices = item.places_list;
    const dialog = sheet(
      t("cellar.move.title"),
      h(
        "div",
        { class: "group" },
        choices.map((place) =>
          h("button", {
            type: "button", class: "row row--link row--button",
            onClick: async () => {
              if (place.kind === "grid") {
                dialog.close();
                location.hash = `#/cave/emplacements/${place.id}?deplacer=${bottle.id}&fiche=${item.id}`;
                return;
              }
              const next = await act(() => updateCellarBottle(bottle.id, { ...bottleBody(bottle), place_id: place.id, slot_row: null, slot_col: null }, todayIso()), t("cellar.move.done"));
              if (next) dialog.close();
            },
          },
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, placeText(place)), h("span", { class: "muted small" }, t(`cellar.place.kind.${place.kind}`))),
          place.id === bottle.place_id && icon("check", "accent-text"),
          icon("chev-r", "muted")),
        ),
      ),
      !item.household.places_limited && h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: async () => {
        const next = await act(() => updateCellarBottle(bottle.id, { ...bottleBody(bottle), place_id: null, slot_row: null, slot_col: null }, todayIso()), t("cellar.move.done"));
        if (next) dialog.close();
      } }, t("cellar.move.none")),
    );
  }

  // Niveau par quarts, enregistré tout de suite : le régler entame la bouteille, « Pleine » la
  // referme. Une entamée sans niveau connu compte pour ¾.
  const bottleLevel = (bottle) => (bottle.status === "opened" ? bottle.level ?? 3 : 4);
  function levelPicker(bottle, { onPicked = null } = {}) {
    return levelChoices(bottleLevel(bottle), {
      save: (level) => act(() => setCellarBottleLevel(bottle.id, level, todayIso()), t("cellar.level.saved")),
      onPicked,
    });
  }

  // Achat ou cadeau d'une bouteille en cave ; au choix, pour toutes les bouteilles de ce vin.
  function purchaseSheet(bottle) {
    const fields = purchaseFields(bottle);
    // Bière : la date limite se corrige ici, avec l'achat.
    const before = item.type === "beer" ? bestBeforeField("purchase-best-before", bottle.best_before) : null;
    const others = item.bottles.filter((b) => b.id !== bottle.id && b.id > 0 && ["cellar", "opened"].includes(b.status));
    const all = others.length > 0 && h("input", { type: "checkbox", id: "purchase-all", checked: true });
    const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
    const save = h("button", { type: "button", class: "btn btn--primary btn--block" }, t("common.save"));
    const dialog = sheet(
      t("cellar.purchase.title"),
      status,
      h("div", { class: "stack" },
        before?.node,
        fields.node,
        all && h("label", { class: "check", for: "purchase-all" }, all, h("span", {}, t("cellar.purchase.all", { n: others.length + 1 }))),
        save),
    );
    save.addEventListener("click", async () => {
      replaceChildren(status);
      const values = fields.read();
      if (values.error) {
        replaceChildren(status, h("p", {}, t(`cellar.error.${values.error}`)));
        status.focus();
        return;
      }
      if (before) values.best_before = before.read();
      const targets = all?.checked ? [bottle, ...others] : [bottle];
      save.disabled = true;
      const next = await act(async () => {
        let last = null;
        for (const target of targets) last = await updateCellarBottle(target.id, { ...bottleBody(target), ...values }, todayIso());
        return last;
      }, t("common.saved"));
      save.disabled = false;
      if (next) dialog.close();
    });
  }

  function bottleSheet(bottle) {
    const { where, extra } = bottleLine(bottle);
    const opened = bottle.status === "opened";
    const dialog = sheet(
      where,
      extra && h("p", { class: "muted small" }, extra),
      opened && h("p", { class: "notice", role: "status" }, t("cellar.bottle.opened.since", { date: dayText(bottle.opened_on) })),
      item.type !== "beer" && levelPicker(bottle),
      h(
        "div",
        { class: "stack stack--sm" },
        h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => {
          dialog.close();
          outSheet(bottle, { finished: opened });
        } }, t(opened ? "cellar.finished.action" : "cellar.out.action")),
        h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => {
          dialog.close();
          moveSheet(bottle);
        } }, t("cellar.move.action")),
        h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => {
          dialog.close();
          purchaseSheet(bottle);
        } }, t("cellar.purchase.title")),
        h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
          const ok = await confirmAction({ title: t("cellar.bottle.delete.title"), text: t("cellar.bottle.delete.text"), confirm: t("cellar.bottle.delete"), danger: true });
          if (ok && (await act(() => deleteCellarBottle(bottle.id, todayIso()), t("cellar.bottle.deleted")))) dialog.close();
        } }, t("cellar.bottle.delete")),
      ),
    );
  }

  function addBottlesSheet() {
    const editor = bottlesEditor(item.places_list, { limited: item.household.places_limited, type: item.type });
    const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
    const save = h("button", { type: "button", class: "btn btn--primary btn--block" }, t("cellar.bottles.add.confirm"));
    const dialog = sheet(t("cellar.bottles.add"), status, editor.node, save);
    save.addEventListener("click", async () => {
      replaceChildren(status);
      save.disabled = true;
      const result = await editor.read();
      if (result.error) {
        replaceChildren(status, h("p", {}, t(`cellar.error.${result.error}`)));
        status.focus();
        save.disabled = false;
        return;
      }
      const next = await act(() => addCellarBottles(item.id, result.bottles, todayIso()), t(result.bottles.length === 1 ? "cellar.bottles.added.one" : "cellar.bottles.added.other", { n: result.bottles.length }));
      save.disabled = false;
      if (next) dialog.close();
    });
  }

  function tastingSheet(tasting = null) {
    const fields = tastingFields("t", tasting);
    const save = h("button", { type: "button", class: "btn btn--primary btn--block" }, t("common.save"));
    const dialog = sheet(
      t(tasting ? "cellar.tasting.edit" : "cellar.tasting.add"),
      fields.nodes,
      save,
      tasting && h("button", { type: "button", class: "btn btn--ghost btn--danger-text btn--block", onClick: async () => {
        const ok = await confirmAction({ title: t("cellar.tasting.delete.title"), confirm: t("cellar.tasting.delete"), danger: true });
        if (ok && (await act(() => deleteCellarTasting(tasting.id, todayIso()), t("cellar.tasting.deleted")))) dialog.close();
      } }, t("cellar.tasting.delete")),
    );
    save.addEventListener("click", async () => {
      save.disabled = true;
      const body = fields.read();
      const next = await act(() => (tasting ? updateCellarTasting(tasting.id, body, todayIso()) : addCellarTasting(item.id, body, todayIso())), t("cellar.tasting.saved"));
      save.disabled = false;
      if (next) dialog.close();
    });
  }

  // Spiritueux : la source est dite une fois, en pied de page ; seuls les avertissements
  // (valeur déduite, lecture à vérifier) restent à côté du champ. Le vin garde ses pastilles.
  const fieldPill = (key) => fieldOriginPill(item.provenance[key], item.type);

  function detailRows() {
    const d = shownDetails();
    const row = (key, label, value) =>
      value != null && value !== "" && value !== false && h("div", { class: "detail-cell", "data-key": key }, h("dt", {}, label, fieldPill(key)), h("dd", {}, String(value)));
    const list = (value) => (value?.length ? value.join(", ") : "");
    const rows = [
      row("producer", t(`cellar.field.producer.${item.type === "wine" ? "wine" : item.type === "beer" ? "beer" : "spirit"}`), item.producer),
      item.type === "wine" && row("color", t("cellar.field.color"), item.color && t(`cellar.color.short.${item.color}`)),
      item.type === "other_spirit" && row("subtype", t("cellar.field.subtype"), item.subtype),
      row("appellation", t("cellar.field.appellation"), d.appellation),
      row("category", t(item.type === "gin" ? "cellar.field.style" : "cellar.field.category"), ["whisky", "rum"].includes(item.type) && d.category && categoryText(item)),
      row("bottler", t("cellar.field.bottler"), d.bottler && t(`cellar.bottler.${d.bottler}`)),
      row("region", t(item.type === "rum" ? "cellar.field.zone" : "cellar.field.region"), item.region),
      row("country", t("cellar.field.country"), item.country),
      row("vintage", t("cellar.field.vintage"), item.vintage),
      row("grapes", t("cellar.field.grapes"), list(d.grapes)),
      row("age", t("cellar.field.age"), d.age != null && t("cellar.age.value", { n: d.age })),
      row("cask", t("cellar.field.cask"), d.cask),
      row("peat", t("cellar.field.peat"), d.peat && t(`cellar.peat.long.${d.peat}`)),
      item.type === "beer" && beerColorText(d.beer_color) && h("div", { class: "detail-cell", "data-key": "beer_color" },
        h("dt", {}, t("cellar.field.beer_color"), fieldPill("beer_color")), h("dd", {}, beerColorDot(d.beer_color), beerColorText(d.beer_color))),
      row("style", t("cellar.field.style"), d.style && styleText(d.style)),
      row("sugar", t("cellar.field.sugar"), d.sugar != null && t("cellar.sugar.value", { n: number(d.sugar) })),
      row("botanicals", t("cellar.field.botanicals"), list(d.botanicals)),
      row("abv", t("cellar.field.abv"), item.abv != null && `${number(item.abv)} %`),
      row("ibu", t("cellar.field.ibu"), d.ibu != null && String(d.ibu)),
      row("drink_from", t("cellar.field.window"), windowYears(item)),
      row("peak", t("cellar.field.peak"), d.peak),
      row("serving_temp", t("cellar.field.serving_temp"), d.serving_temp),
      row("decanting", t("cellar.field.decanting"), d.decanting != null && t("cellar.decanting.value", { n: d.decanting })),
      row("pairings", t("cellar.field.pairings"), list(d.pairings)),
    ].filter(Boolean);
    return rows;
  }

  // Détails en cases sur deux colonnes, dans l'ordre de la fiche : une valeur longue prend
  // toute la largeur, et une case restée seule en fin de ligne s'élargit (pas de trou).
  function detailsGrid() {
    const rows = detailRows();
    if (!rows.length) return null;
    const wide = (row) => Math.max(row.querySelector("dd").textContent.length, row.querySelector("dt").textContent.trim().length * 0.75) > 20;
    let alone = null; // case étroite qui attend sa voisine sur la ligne
    for (const row of rows) {
      if (wide(row)) {
        alone?.classList.add("detail-cell--wide");
        alone = null;
        row.classList.add("detail-cell--wide");
      } else alone = alone ? null : row;
    }
    alone?.classList.add("detail-cell--wide");
    return h("dl", { class: "detail-grid" }, rows);
  }

  function detailsCard(canWrite) {
    const grid = detailsGrid();
    const grapeMinds = item.type === "wine" && canWrite && h("button", { type: "button", class: "link-button link-button--small", onClick: () => grapeMindsSheet({
      household: item.household.id, name: item.name, producer: item.producer, vintage: item.vintage, profile, toast,
      current: item,
      onApply: async (fields) => Boolean(await act(() => applyItem(fields), t("cellar.grapeminds.applied"))),
    }) }, icon("link", "icon--sm"), t("cellar.grapeminds.button"));
    if (!grid && !grapeMinds) return null;
    return h(
      "section",
      { class: "card stack stack--sm", "aria-labelledby": "item-details" },
      h("div", { class: "card-head" }, h("h2", { class: "card-title", id: "item-details" }, t("cellar.details.title")), grapeMinds),
      grid ?? h("p", { class: "muted small" }, t("cellar.details.none")),
    );
  }

  // Compléter depuis… : chercher la bouteille en ligne par son nom, puis reprendre ce qu'on
  // coche des fiches trouvées (un ou plusieurs sites, réunies).
  function lookupSheet() {
    let dialog = null;
    const search = lookupSearch({
      household: item.household.id, producer: item.producer, name: item.name, type: item.type, auto: true,
      onPick: (sources) => {
        dialog.close();
        completeSheet({ item, sources, onApplied: (action) => act(action, t("cellar.complete.done")) });
      },
    });
    dialog = sheet(t("cellar.complete.search"), search.node);
  }

  function referenceNotes() {
    const d = shownDetails();
    const keys = ["nose", "palate", "finish"].filter((key) => d[key]);
    if (!keys.length) return null;
    // Textes longs : l'étiquette au-dessus du texte.
    return h(
      "div",
      { class: "stack" },
      h("div", { class: "stack" }, keys.map((key) =>
        h("div", { class: "stack stack--xs" }, h("p", { class: "muted small" }, t(`cellar.field.${key}`), " ", fieldPill(key)), h("p", { class: "pre-line" }, d[key])))),
    );
  }

  // Textes de la fiche, chacun sous son titre ; le profil de goût seulement si demandé.
  const DESCRIPTION_KEYS = ["description", "pairing_note", "window_note"];
  const hasFlavor = () => Boolean(item.details.flavor && Object.keys(item.details.flavor).length > 0);

  function texts(keys, { withFlavor = false } = {}) {
    const d = shownDetails();
    const sections = keys.filter((key) => d[key]);
    const flavor = withFlavor && hasFlavor();
    if (!sections.length && !flavor) return null;
    return h(
      "div",
      { class: "stack" },
      sections.map((key) =>
        h("div", { class: "stack stack--xs" }, h("h3", { class: "card-title" }, t(`cellar.field.${key}`)), h("p", { class: "pre-line" }, d[key]), item.type === "wine" && sourceLine(item.provenance[key]))),
      flavor && h(
        "div",
        { class: "stack stack--sm" },
        h("h3", { class: "card-title" }, t("cellar.field.flavor")),
        h("dl", { class: "flavor" }, FLAVORS.filter((key) => d.flavor[key] != null).map((key) =>
          h("div", { class: "flavor__row" },
            h("dt", {}, t(`cellar.flavor.${key}`)),
            h("dd", {}, h("span", { class: "flavor__bar", style: `--level: ${d.flavor[key] * 20}%`, role: "img", "aria-label": t("cellar.flavor.value", { n: d.flavor[key] }) }))))),
        sourceLine(item.provenance.flavor),
      ),
    );
  }

  function bottlesSection(canWrite) {
    const present = item.bottles.filter((b) => ["cellar", "opened"].includes(b.status));
    const gone = item.bottles.filter((b) => !["cellar", "opened"].includes(b.status));
    const line = (bottle) => {
      const { where, extra } = bottleLine(bottle);
      const opened = bottle.status === "opened";
      const content = [
        h("span", { class: "row__main row__main--col" },
          h("span", { class: "row__title" }, where),
          h("span", { class: "muted small" }, [opened && (bottle.opened_on ? t("cellar.opened.on", { date: shortDay(bottle.opened_on) }) : t("cellar.bottle.opened")), extra].filter(Boolean).join(" · "))),
        // Jauge d'un spiritueux toujours, d'un vin une fois entamé (comme dans la liste), jamais d'une bière.
        (opened || !["wine", "beer"].includes(item.type)) && levelGauge(bottleLevel(bottle)),
      ];
      return canWrite
        ? h("button", { type: "button", class: "row row--link row--button", "aria-label": t("cellar.bottle.actions", { where }), onClick: () => bottleSheet(bottle) }, content, icon("more", "muted"))
        : h("div", { class: "row" }, content);
    };
    return h(
      "div",
      { class: "stack stack--sm" },
      present.length > 0 ? h("div", { class: "group group--flat" }, present.map(line)) : h("p", { class: "muted small" }, t("cellar.bottles.none")),
      canWrite && h("button", { type: "button", class: "btn btn--soft btn--block", onClick: addBottlesSheet }, icon("plus"), t("cellar.bottles.add")),
      gone.length > 0 && h(
        "details",
        { class: "card" },
        h("summary", { class: "row__title" }, t("cellar.bottles.gone", { n: gone.length })),
        h("div", { class: "group group--flat" }, gone.map((bottle) =>
          h("div", { class: "row" },
            h("span", { class: "row__main row__main--col" },
              h("span", { class: "row__title" }, t(`cellar.status.${bottle.status}`)),
              h("span", { class: "muted small" }, [bottle.out_on && dayText(bottle.out_on), bottleLine(bottle).where].filter(Boolean).join(" · "))),
            canWrite && h("button", { type: "button", class: "btn btn--ghost btn--fit", onClick: () => act(() => restoreCellarBottle(bottle.id, todayIso()), t("cellar.restored")) }, t("cellar.restore"))))),
      ),
    );
  }

  function reviewsSection() {
    const mine = item.reviews.find((r) => r.mine);
    const others = item.reviews.filter((r) => !r.mine);
    const comment = h("textarea", { class: "field", id: "review-comment", rows: "3", maxlength: "5000", placeholder: t("cellar.review.placeholder") });
    comment.value = mine?.comment ?? "";
    let rating = mine?.rating ?? null;
    const save = (message) => act(() => reviewCellarItem(item.id, { rating, comment: comment.value.trim() }, todayIso()), message);
    return h(
      "div",
      { class: "stack stack--sm" },
      h(
        "div",
        { class: "stack stack--sm" },
        starRating(rating, (value) => {
          rating = value;
          save(t("cellar.review.saved"));
        }),
        h("label", { class: "visually-hidden", for: "review-comment" }, t("cellar.review.comment")),
        comment,
        h("button", { type: "button", class: "btn btn--secondary btn--fit", onClick: () => save(t("cellar.review.saved")) }, t("cellar.review.save")),
      ),
      others.length > 0 && h("div", { class: "group group--flat" }, others.map((review) =>
        h("div", { class: "row" },
          h("span", { class: "avatar avatar--xs", "aria-hidden": "true" }, (review.name || "?").charAt(0).toUpperCase()),
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, review.name, review.rating != null && h("span", { class: "muted" }, ` · ${t("rating.value", { value: number(review.rating) })}`)),
            review.comment && h("span", { class: "muted small pre-line" }, review.comment))))),
    );
  }

  function tastingsSection() {
    return h(
      "div",
      { class: "stack stack--sm" },
      item.tastings.length > 0 && h("div", { class: "group group--flat" }, item.tastings.map((tasting) => {
        const content = [
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, [dayText(tasting.tasted_on), tasting.name, tasting.rating != null && t("rating.value", { value: number(tasting.rating) })].filter(Boolean).join(" · ")),
            tasting.comment && h("span", { class: "small pre-line" }, tasting.comment),
            (tasting.place || tasting.guests.length > 0) && h("span", { class: "muted small" },
              [tasting.place, tasting.guests.length > 0 && t("cellar.tasting.with", { names: tasting.guests.join(", ") })].filter(Boolean).join(" · "))),
        ];
        return tasting.mine
          ? h("button", { type: "button", class: "row row--link row--button", "aria-label": t("cellar.tasting.edit.label", { date: dayText(tasting.tasted_on) }), onClick: () => tastingSheet(tasting) }, content, icon("pencil", "muted"))
          : h("div", { class: "row" }, content);
      })),
      h("button", { type: "button", class: "btn btn--soft btn--compact btn--block", onClick: () => tastingSheet() }, icon("plus"), t("cellar.tasting.add")),
    );
  }

  const presentBottles = () => item.bottles.filter((b) => ["cellar", "opened"].includes(b.status));
  // Bouteille entamée montrée en haut : la plus anciennement ouverte.
  const openedBottle = () => presentBottles().filter((b) => b.status === "opened").sort((a, b) => String(a.opened_on).localeCompare(String(b.opened_on)))[0];
  let busy = false;
  const once = async (action) => {
    if (busy) return;
    busy = true;
    try {
      await action();
    } finally {
      busy = false;
    }
  };

  // Bière : la bouteille à boire le plus tôt d'abord (sans date, en dernier).
  const soonest = (bottles) => [...bottles].sort((a, b) => (a.best_before ?? "9999").localeCompare(b.best_before ?? "9999"))[0];
  // Contenances des bouteilles en cave, de la plus petite à la plus grande (non précisée en dernier).
  const presentVolumes = () => [...new Set(presentBottles().map((b) => b.volume_ml ?? null))]
    .sort((a, b) => (a == null) - (b == null) || (a ?? 0) - (b ?? 0));
  const ofVolume = (volume) => (b) => (b.volume_ml ?? null) === volume;
  const volumeName = (volume) => (volume ? volumeText(volume) : t("cellar.volume.unknown"));

  // Bouteille qui sort d'un « − » : l'entamée, sinon (bière) la plus tôt à boire, sinon la première.
  function nextOut(volume) {
    const bottles = presentBottles().filter(volume === undefined ? () => true : ofVolume(volume));
    return bottles.filter((b) => b.status === "opened").sort((a, b) => String(a.opened_on).localeCompare(String(b.opened_on)))[0]
      ?? (item.type === "beer" ? soonest(bottles) : bottles[0]);
  }

  // « − » avec plusieurs contenances en cave : on choisit laquelle sort.
  const outItems = () => presentVolumes().map((volume) => {
    const bottle = nextOut(volume);
    return { text: volumeName(volume), hint: bottle?.best_before ? t("cellar.qty.before", { date: dayText(bottle.best_before) }) : null, onSelect: () => quickOut(volume) };
  });

  // « + » avec plusieurs contenances : l'une d'elles, ou une autre (feuille d'ajout).
  const addItems = () => {
    const last = [...item.bottles].sort((a, b) => b.id - a.id)[0];
    return [
      ...presentVolumes().map((volume) => ({ text: volumeName(volume), hint: last && ofVolume(volume)(last) ? t("cellar.qty.like_last") : null, onSelect: () => quickAdd(volume) })),
      { separator: true },
      { icon: "plus", text: t("cellar.qty.other_volume"), onSelect: () => addBottlesSheet() },
    ];
  };

  // « − » : une bouteille sortie tout de suite, comme bue (l'entamée d'abord), avec « Annuler ».
  function quickOut(volume) {
    return once(async () => {
      const bottle = nextOut(volume);
      if (!bottle) return;
      const next = await attempt(() => takeOutCellarBottle(bottle.id, { status: "drunk" }, todayIso()), toast);
      if (!next) return;
      refresh(next);
      toast(wasQueued(next) ? t("offline.queued.out") : t(next.count ? "cellar.qty.out.done" : "cellar.qty.out.last"), {
        label: t("common.undo"),
        onClick: async () => {
          const back = await attempt(() => restoreCellarBottle(bottle.id, todayIso(), { slot_row: bottle.slot_row, slot_col: bottle.slot_col }), toast);
          if (back) refresh(back);
        },
      });
    });
  }

  // « + » : une bouteille ajoutée tout de suite, comme la dernière (emplacement, contenance,
  // prix, achat ; première case libre d'un casier), avec « Annuler ».
  function quickAdd(volume) {
    return once(async () => {
      const model = [...item.bottles].filter(volume === undefined ? () => true : ofVolume(volume)).sort((a, b) => b.id - a.id)[0];
      const place = model && item.places_list.find((p) => p.id === model.place_id);
      if (!model || (model.place_id != null && !place)) {
        addBottlesSheet();
        return;
      }
      let slot = [null, null];
      // Sans réseau, pas de case : la bouteille ira dans l'emplacement, sans case.
      if (place?.kind === "grid" && navigator.onLine) {
        const free = await attempt(() => freeSlots(place.id, 1), toast);
        if (!free) return;
        slot = free[0] ?? slot;
      }
      const body = {
        place_id: model.place_id, slot_row: slot[0], slot_col: slot[1], volume_ml: model.volume_ml, price: model.price,
        purchased_on: model.purchased_on, purchased_at: model.purchased_at, barcode: model.barcode, best_before: model.best_before ?? null,
      };
      const known = new Set(item.bottles.map((b) => b.id));
      const next = await attempt(() => addCellarBottles(item.id, [body], todayIso()), toast);
      if (!next) return;
      refresh(next);
      const added = next.bottles.find((b) => !known.has(b.id));
      toast(t(wasQueued(next) ? "offline.queued.add" : "cellar.qty.add.done", { where: added ? bottleLine(added).where : "" }), added && {
        label: t("common.undo"),
        onClick: async () => {
          const back = await attempt(() => deleteCellarBottle(added.id, todayIso()), toast);
          if (back) refresh(back);
        },
      });
    });
  }

  // Niveau de la bouteille en cours (l'entamée, sinon une pleine), d'un geste depuis le haut de la fiche.
  function levelSheet(bottle) {
    const dialog = sheet(
      t("cellar.level.sheet", { name: itemTitle(item) }),
      bottle.status === "opened" && bottle.opened_on && h("p", { class: "notice", role: "status" }, t("cellar.bottle.opened.since", { date: dayText(bottle.opened_on) })),
      levelPicker(bottle, { onPicked: () => dialog.close() }),
      h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => {
        dialog.close();
        outSheet(bottle, { finished: true });
      } }, t("cellar.finished.action")),
    );
  }

  // Haut de la fiche, à côté de la photo : la note (ligne 1), puis « 2 bt » et un petit
  // « − | + » (ligne 2) ; à droite, sur les deux lignes, la jauge de l'entamée.
  function itemMeta(canWrite) {
    // Goûté ailleurs : la note des dégustations, sans bouteille ni − / +.
    if (item.elsewhere) {
      const rating = item.tasted?.rating;
      return h("div", { class: "item-meta" },
        rating != null && h("p", { class: "item-rating" },
          h("span", { class: "item-rating__stars", "aria-hidden": "true" }, starIcons(rating)),
          h("span", { class: "small strong", "aria-hidden": "true" }, t("cellar.rating.short", { value: number(rating) })),
          h("span", { class: "visually-hidden" }, t("rating.value", { value: number(rating) }))),
        h("div", { class: "item-meta__qty" }, h("span", { class: "chip" }, t("cellar.elsewhere.badge"))));
    }
    const n = presentBottles().length;
    // Plus d'une contenance en cave : « 2 × 33 cl · 1 × 75 cl », et « − » / « + » demandent laquelle.
    const volumes = presentVolumes();
    const several = () => presentVolumes().length > 1;
    const sizes = volumes.length > 1 && volumes.map((volume) => t("cellar.qty.sizes", { n: presentBottles().filter(ofVolume(volume)).length, volume: volumeName(volume) })).join(" · ");
    const current = openedBottle() ?? presentBottles()[0];
    const level = current && bottleLevel(current);
    const gaugeLabel = current && t("cellar.qty.level.label", { level: levelText(level) });
    // Une bière ne s'entame pas : pas de jauge.
    const gauge = current && item.type !== "beer" && (canWrite
      ? h("button", { type: "button", class: "qty-gauge", "aria-label": gaugeLabel, onClick: () => levelSheet(current) }, levelGauge(level, { label: false }))
      : h("span", { class: "qty-gauge", role: "img", "aria-label": gaugeLabel }, levelGauge(level, { label: false })));
    return h(
      "div",
      { class: "item-meta" },
      householdRating(),
      h(
        "div",
        { class: "item-meta__qty" },
        h("p", { class: "item-meta__count" },
          h("span", { "aria-hidden": "true" }, h("span", { class: "item-meta__n" }, String(n)), " ", t("cellar.qty.short")),
          h("span", { class: "visually-hidden" }, `${n} ${tn("cellar.qty.unit", n)} ${t("cellar.qty.in_cellar")}`)),
        canWrite && h("span", { class: "qty-step qty-step--small" },
          attachMenu(h("button", { type: "button", "aria-label": t("cellar.qty.out"), disabled: n === 0 }, icon("minus")),
            { label: t("cellar.qty.out.menu"), items: () => [{ heading: t("cellar.qty.out.menu") }, ...outItems()], direct: () => !several() && (quickOut(), true) }),
          attachMenu(h("button", { type: "button", "aria-label": t("cellar.qty.add") }, icon("plus")),
            { label: t("cellar.qty.add.menu"), items: () => [{ heading: t("cellar.qty.add.menu") }, ...addItems()], direct: () => !several() && (quickAdd(presentVolumes()[0]), true) })),
      ),
      sizes && h("p", { class: "item-meta__sizes muted small" }, sizes),
      gauge,
    );
  }

  // Note du foyer en étoiles ; la toucher, ou « Noter » sans note, ouvre l'onglet « Avis ».
  function householdRating() {
    if (item.rating == null) {
      return h("p", { class: "item-rating" }, h("button", { type: "button", class: "link-button link-button--small", onClick: rateNow }, icon("star", "icon--sm"), t("cellar.rate")));
    }
    const value = number(item.rating);
    return h("p", { class: "item-rating" }, h(
      "button",
      { type: "button", class: "item-rating__button", "aria-label": t("cellar.rating.open", { value }), onClick: rateNow },
      h("span", { class: "item-rating__stars", "aria-hidden": "true" }, starIcons(item.rating)),
      h("span", { class: "small strong", "aria-hidden": "true" }, t("cellar.rating.short", { value })),
      item.rating_count > 1 && h("span", { class: "muted small", "aria-hidden": "true" }, tn("cellar.rating.count", item.rating_count, { count: item.rating_count })),
    ));
  }

  // Onglets sous les détails : le premier qui existe s'ouvre d'office, puis l'onglet
  // choisi est gardé pendant la visite de la fiche.
  let currentTab = null;
  const tabsBox = h("div", { class: "stack stack--sm" });

  function tabList(canWrite) {
    const d = item.details;
    const hasDescription = DESCRIPTION_KEYS.some((key) => d[key]);
    const hasNotes = ["nose", "palate", "finish", "tasting_note"].some((key) => d[key]) || hasFlavor();
    const section = (id, title, content) => content && h("section", { class: "stack stack--sm", "aria-labelledby": id }, h("h3", { class: "card-title", id }, title), content);
    // Goûté ailleurs : ni rangement ni avis à part, la note vient des dégustations.
    const tastingsTab = { id: "tastings", label: t("cellar.tastings"), content: () => tastingsSection() };
    return [
      item.elsewhere && tastingsTab,
      hasDescription && { id: "description", label: t("cellar.tab.description"), content: () => [texts(DESCRIPTION_KEYS), translationNote(translation, id, translationContext)] },
      hasNotes && { id: "notes", label: t("cellar.tab.notes"), content: () => [section("item-ref-notes", t("cellar.notes.title"), referenceNotes()), texts(["tasting_note"], { withFlavor: true }), !hasDescription && translationNote(translation, id, translationContext)] },
      !item.elsewhere && { id: "bottles", label: t("cellar.tab.bottles"), content: () => bottlesSection(canWrite) },
      !item.elsewhere && { id: "review", label: t("cellar.tab.review"), content: () => [section("item-review", t("cellar.review.title"), reviewsSection()), section("item-tastings", t("cellar.tastings"), tastingsSection())] },
      !item.elsewhere && cookTotal > 0 && { id: "cook", label: t("cellar.tab.cook"), content: () => cookBox },
    ].filter(Boolean);
  }

  function drawTabs({ focus = false } = {}) {
    const canWrite = item.household.access === "write";
    const tabs = tabList(canWrite);
    const current = tabs.find((tab) => tab.id === currentTab) ?? tabs[0];
    currentTab = current.id;
    const select = (id) => {
      currentTab = id;
      drawTabs({ focus: true });
    };
    const buttons = tabs.map((tab, index) => h("button", {
      type: "button", class: "tabs__tab", role: "tab", id: `item-tab-${tab.id}`, "aria-controls": "item-panel",
      "aria-selected": String(tab === current), tabindex: tab === current ? "0" : "-1",
      onClick: () => select(tab.id),
      onKeydown: (event) => {
        const to = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
        if (to == null) return;
        event.preventDefault();
        select(tabs[(to + tabs.length) % tabs.length].id);
      },
    }, tab.label));
    replaceChildren(
      tabsBox,
      h("div", { class: "item-tabs" }, h("div", { class: "tabs", role: "tablist", "aria-label": t("cellar.tabs.label") }, buttons)),
      h("div", { class: "card stack item-panel", role: "tabpanel", id: "item-panel", "aria-labelledby": `item-tab-${current.id}` }, current.content()),
    );
    const active = buttons[tabs.indexOf(current)];
    if (focus) active.focus();
    // Barre qui défile de côté : l'onglet courant reste visible.
    requestAnimationFrame(() => {
      const list = active.parentElement;
      const box = list.getBoundingClientRect();
      const tab = active.getBoundingClientRect();
      if (tab.left < box.left) list.scrollLeft -= box.left - tab.left;
      else if (tab.right > box.right) list.scrollLeft += tab.right - box.right;
    });
  }

  function rateNow() {
    currentTab = "review";
    drawTabs();
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    tabsBox.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
    tabsBox.querySelector(".stars__input")?.focus({ preventScroll: true });
  }

  // « À racheter » : un signet dans l'en-tête, posé ou enlevé d'un geste (commun au foyer).
  const rebuyButton = item.household.access === "write" && h("button", {
    type: "button", class: "icon-btn icon-btn--flat icon-btn--toggle", "aria-label": t("cellar.rebuy.on"),
    onClick: () => once(async () => {
      const on = !item.rebuy_at;
      await act(() => setCellarRebuy(item.id, on, todayIso()), t(on ? "cellar.rebuy.added" : "cellar.rebuy.removed"));
    }),
  }, icon("bookmark"));

  // Partager : un lien public vers la fiche (jamais le stock, l'emplacement ni le prix).
  const share = shareControls({ kind: "bottle", objectId: item.id, title: itemTitle(item), toast, flat: true });

  async function removeItem() {
    const ok = await confirmAction({ title: t("cellar.delete.title", { name: itemTitle(item) }), text: t("cellar.delete.text"), confirm: t("cellar.delete"), danger: true });
    if (!ok) return;
    if (await attempt(() => deleteCellarItem(item.id).then(() => true), toast)) {
      toast(t("cellar.deleted"));
      location.hash = back;
    }
  }

  // Menu ⋯ de l'en-tête : partager, la fiche d'origine (La Maison du Whisky, Whiskies du Monde, Untappd, V and B : la voir, la
  // relire), compléter depuis les sites en ligne,
  // supprimer. Relu à chaque ouverture : la fiche change après une mise à jour.
  function menuItems() {
    const canWrite = item.household.access === "write";
    const url = safeHref(item.details.source_url);
    const linked = siteOfUrl(url);
    // Traduire : la lecture suffit ; modifier la traduction demande l'écriture.
    const translating = translationMenuItems(translation, id, translationContext, { edit: canWrite && (() => editTranslation(translation, item, translationContext)) });
    return [
      ...translating,
      !share.button.hidden && { icon: "send", text: t("share.button"), onSelect: () => share.button.click() },
      url && { icon: "link", text: t(linked ? linked.text.open : "cellar.source.open"), href: url, external: true },
      // Une fiche lue sur un site peut être relue pour reprendre ce qui a changé ou manque.
      linked && canWrite && { icon: "refresh", text: t(linked.text.updateMenu), onSelect: () => siteUpdateSheet({ site: linked, item, onApplied: (action) => act(action, t("cellar.lmdw.update.done")) }) },
      canWrite && { icon: "search", text: t("cellar.complete.menu"), onSelect: lookupSheet },
      canWrite && { icon: "trash", text: t("cellar.delete"), onSelect: removeItem, danger: true },
    ].filter(Boolean);
  }
  const moreButton = actionMenu({ label: t("cellar.actions"), items: menuItems, buttonClass: "icon-btn icon-btn--flat" });
  // Sans aucune action (lecture seule, liens publics coupés, pas de source), pas de bouton.
  const drawMore = () => { moreButton.hidden = !menuItems().length; };
  new MutationObserver(drawMore).observe(share.button, { attributes: true, attributeFilter: ["hidden"] });

  function draw() {
    const canWrite = item.household.access === "write";
    titleNode.textContent = itemTitle(item);
    document.title = `${itemTitle(item)} · ${t("app.name")}`;
    if (rebuyButton) rebuyButton.setAttribute("aria-pressed", String(Boolean(item.rebuy_at)));
    drawMore();
    drawTabs();
    replaceChildren(
      box,
      // Sur ordinateur, deux colonnes : la carte du haut et les détails à gauche,
      // les onglets et le bas de fiche à droite.
      h(
        "div",
        { class: "item-side" },
        h("div", { class: "card item-top" }, h(
          "div",
          { class: "cellar-hero" },
          item.photo_id ? photoButton(item.photo_id, "cellar-hero__photo", itemTitle(item)) : h("div", { class: "cellar-hero__photo cellar-hero__photo--empty", "aria-hidden": "true" }, itemDot(item), icon("bottle", "icon--lg")),
          h(
            "div",
            { class: "stack stack--xs cellar-hero__text" },
            // Le type seul : le domaine, la catégorie et le pays sont dans les détails.
            h("p", { class: "muted small" }, typeText(item)),
            FLAGS.some((flag) => item.details[flag]) && h("div", { class: "facts" }, FLAGS.filter((flag) => item.details[flag]).map((flag) => h("span", { class: "chip" }, t(`cellar.flag.${flag}`)))),
            item.type === "beer"
              ? h("div", { class: "row-actions row-actions--wrap" }, windowBadge(item.window, "beer"), item.count > 0 && beforeText(item) && h("span", { class: "muted small" }, beforeText(item)))
              : h("div", { class: "row-actions row-actions--wrap" }, windowBadge(item.window), windowYears(item) && h("span", { class: "muted small" }, windowYears(item))),
            itemMeta(canWrite),
            item.rebuy_at && h("p", {}, h("span", { class: "chip chip--accent" }, icon("bookmark", "icon--xs"), t("cellar.rebuy.on"))),
            // « J'en ai acheté » : les bouteilles entrent en cave, la fiche devient une fiche ordinaire.
            item.elsewhere && canWrite && h("button", { type: "button", class: "btn btn--soft btn--compact", onClick: addBottlesSheet }, icon("plus"), t("cellar.elsewhere.bought")),
            // Repère : prévue pour un repas partagé (aucune réservation, rien n'est retiré seul).
            (item.meals ?? []).map((meal) => h("p", {}, h("a", { class: "chip chip--accent cellar-meal", href: `#/repas/${meal.id}` }, icon("users", "icon--xs"),
              tn(meal.past ? "cellar.meal.past" : "cellar.meal.planned", meal.bottles ?? 1, { n: meal.bottles ?? 1, title: meal.title })))),
          ),
        )),
        detailsCard(canWrite),
      ),
      h(
        "div",
        { class: "item-main" },
        tabsBox,
      ),
    );
  }

  const applyItem = (fields) => applyWine(item.id, fields, todayIso());

  draw();
  if (query.get("ajout") === "1" && item.household.access === "write") setTimeout(addBottlesSheet, 0);
  // Venue de « Goûté ailleurs » sur une fiche déjà là : noter la dégustation.
  if (query.get("degustation") === "1") {
    history.replaceState(null, "", `#/cave/${item.id}`);
    setTimeout(() => tastingSheet(), 0);
  }
  // Venue de la jauge d'une liste (« Bouteille terminée ») : la sortie de cette bouteille.
  const finishing = item.bottles.find((b) => b.id === Number(query.get("fin")) && ["cellar", "opened"].includes(b.status));
  if (finishing && item.household.access === "write") {
    history.replaceState(null, "", `#/cave/${item.id}`);
    setTimeout(() => outSheet(finishing, { finished: true }), 0);
  }
  return [
    h(
      "header",
      { class: "page-head page-head--tight" },
      h("a", { class: "icon-btn icon-btn--flat", href: back, "aria-label": t("common.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("p", { class: "muted small" }, item.household.name), titleNode),
      rebuyButton,
      item.household.access === "write" && h("a", { class: "icon-btn icon-btn--flat", href: `#/cave/${item.id}/modifier`, "aria-label": t("cellar.edit") }, icon("pencil")),
      moreButton,
    ),
    box,
    share.status,
  ];
}
