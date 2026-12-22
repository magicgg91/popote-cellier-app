// Cave › Compléter les fiches : les fiches venues d'un tableur, encore sans photo ni lien vers
// un site, une par une. Chaque fiche est cherchée d'office sur les sites ; un résultat touché
// ouvre la feuille « Compléter la fiche », où rien n'est repris sans être coché. « Passer »
// laisse la fiche à compléter ; « Arrêter » ramène à la cave, filtrée sur ce qui reste.
import { getCellar, getCellarItem } from "../api.js";
import { attempt, itemDot, itemThumb } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { todayIso } from "../recipe-ui.js";
import { head, noHousehold } from "./cellar-common.js";
import { completeSheet, lookupSearch } from "./cellar-sites.js";

// Le parcours en cours, par foyer : fiches complétées et passées depuis le début. Il survit à
// un aller-retour sur une autre page et repart de zéro une fois fini ou arrêté.
const runs = new Map();

export async function cellarCompleteView({ query, toast, profile, rerender }) {
  const data = await getCellar({ household: query.get("foyer") || undefined, day: todayIso() });
  if (!data.household) return [head(t("cellar.todo.title"), "#/cave"), noHousehold(data, profile, toast, rerender)];
  const { household } = data;
  const cave = `#/cave?foyer=${household.id}`;
  if (household.access !== "write") {
    return [head(t("cellar.todo.title"), cave), h("p", { class: "card empty" }, t("cellar.todo.read_only"))];
  }
  if (!runs.has(household.id)) runs.set(household.id, { done: 0, skipped: new Set() });
  const run = runs.get(household.id);
  const hidden = new Set(data.hidden_types);
  let todo = data.items.filter((item) => item.to_complete && !hidden.has(item.type) && !run.skipped.has(item.id));
  const stop = () => {
    runs.delete(household.id);
    location.hash = `${cave}&filtre=completer`;
  };
  const box = h("div", { class: "stack complete-run" });

  function finish() {
    runs.delete(household.id);
    const skipped = run.skipped.size;
    replaceChildren(box,
      h("section", { class: "card stack stack--sm" },
        h("h2", { class: "card-title import-done" }, icon("check"), t("cellar.todo.end.title")),
        h("p", { role: "status" }, run.done + skipped === 0 ? t("cellar.todo.none")
          : t("cellar.todo.end.counts", { done: tn("cellar.todo.end.done", run.done, { n: run.done }), skipped: tn("cellar.todo.end.skipped", skipped, { n: skipped }) })),
        skipped > 0 && h("p", { class: "muted small" }, t("cellar.todo.end.later"))),
      h("a", { class: "btn btn--primary btn--block", href: skipped > 0 ? `${cave}&filtre=completer` : cave }, t("cellar.todo.back")));
  }

  async function next() {
    if (!todo.length) {
      finish();
      return;
    }
    const summary = todo[0];
    const total = run.done + run.skipped.size + todo.length;
    const position = run.done + run.skipped.size + 1;
    replaceChildren(box, h("p", { class: "loading muted", role: "status" }, t("common.loading")));
    let item;
    try {
      item = await getCellarItem(summary.id, todayIso());
    } catch {
      // Fiche disparue entre-temps : on passe à la suivante.
      todo = todo.slice(1);
      next();
      return;
    }
    const advance = (skipped) => {
      if (skipped) run.skipped.add(item.id);
      else run.done += 1;
      todo = todo.slice(1);
      window.scrollTo(0, 0);
      next();
    };
    const search = lookupSearch({
      household: household.id, producer: item.producer, name: item.name, type: item.type, auto: true,
      onPick: (sources) => completeSheet({
        item, sources,
        texts: { one: "cellar.todo.apply.one", other: "cellar.todo.apply.other" },
        onApplied: async (action) => {
          const saved = await attempt(action, toast);
          if (saved) {
            toast(t("cellar.complete.done"));
            // La feuille se ferme d'abord, puis la fiche suivante s'affiche.
            setTimeout(() => advance(false), 0);
          }
          return saved;
        },
      }),
    });
    const meta = [item.producer, item.region].filter(Boolean).join(" · ");
    replaceChildren(box,
      h("div", { class: "complete-progress" },
        h("p", { class: "small muted", id: "complete-position" }, t("cellar.todo.position", { i: position, n: total })),
        h("div", { class: "complete-progress__bar", role: "progressbar", "aria-labelledby": "complete-position", "aria-valuemin": "0", "aria-valuemax": String(total), "aria-valuenow": String(position - 1) },
          h("span", { style: `width:${Math.round(((position - 1) / total) * 100)}%` }))),
      h("section", { class: "card complete-item", "aria-label": t("cellar.todo.current") },
        itemThumb(item, "cellar-thumb"),
        h("div", { class: "row__main row__main--col" },
          h("a", { class: "row__title complete-item__name", href: `#/cave/${item.id}` }, [item.name, item.vintage].filter(Boolean).join(" ")),
          meta && h("span", { class: "muted small cellar-meta" }, itemDot(item), h("span", {}, meta)),
          h("span", { class: "small complete-item__src" }, icon("import", "icon--xs"), tn("cellar.todo.imported", item.count, { n: item.count })))),
      search.node,
      h("div", { class: "complete-bar" },
        h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => advance(true) }, t("cellar.todo.skip"))));
  }

  next();
  return [
    head(t("cellar.todo.title"), cave, household.name,
      h("button", { type: "button", class: "link-button", onClick: stop }, t("cellar.todo.stop"))),
    box,
  ];
}
