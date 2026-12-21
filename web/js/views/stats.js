// Statistiques : un onglet par module actif (cave, recettes), en lecture seule.
// Les choix (onglet, période, foyer, type, qui) sont dans l'adresse : un lien les garde.
// Chaque graphique a son détail au toucher et un tableau « Voir les chiffres ».
import { getCellarStats, getRecipeStats } from "../api.js";
import { itemTitle, number, typeText } from "../cellar-ui.js";
import { segmentedChoice } from "../components.js";
import { h, icon } from "../dom.js";
import { t, tn } from "../i18n.js";
import { formatDay, starIcons, todayIso } from "../recipe-ui.js";
import { householdButton } from "./cellar-common.js";

const PERIODS = ["3m", "12m", "all"];
const GROUPS = ["red", "sparkling", "white", "rose", "beer", "spirits", "other"];
const WINDOWS = [
  { id: "ending", icon: "clock", tone: "warn" },
  { id: "ready", icon: "wine", tone: "ok" },
  { id: "early", icon: "history", tone: "neutral" },
  { id: "past", icon: "info", tone: "danger" },
];
const SHOWN = 7;
const BASE = "#/statistiques";

const tabEnabled = (profile, id) => profile.modules.some((m) => m.id === id && m.enabled);
const euros = (value, digits = 2) => t("cellar.bottle.price.value", { price: number(value, digits) });

export async function statsView({ profile, query }) {
  const tabs = ["cellar", "recipes"].filter((id) => tabEnabled(profile, id));
  if (!tabs.length) {
    location.replace("#/");
    return [];
  }
  const asked = { cave: "cellar", recettes: "recipes" }[query.get("onglet")];
  const tab = tabs.includes(asked) ? asked : tabs[0];
  const period = PERIODS.includes(query.get("periode")) ? query.get("periode") : "12m";

  // Un changement de choix remplace l'adresse (pas d'entrée d'historique par choix).
  const go = (changes) => {
    const next = new URLSearchParams(query);
    for (const [key, value] of Object.entries(changes)) {
      if (value == null) next.delete(key);
      else next.set(key, value);
    }
    location.replace(`${BASE}?${next}`);
  };
  const periodChoice = segmentedChoice(
    t("stats.period"),
    PERIODS.map((id) => ({ id, content: t(`stats.period.${id}`) })),
    period,
    (id) => go({ periode: id }),
  );

  const body = tab === "cellar" ? await cellarTab(query, period, periodChoice, go) : await recipesTab(query, period, periodChoice, go);
  return [
    h("header", { class: "page-head" }, h("h1", { class: "title page-head__text" }, t("stats.title"))),
    tabs.length > 1 && h("nav", { class: "tabs", "aria-label": t("stats.title") },
      tabs.map((id) => h("a", {
        class: "tabs__tab", href: `${BASE}?onglet=${id === "cellar" ? "cave" : "recettes"}&periode=${period}`,
        "aria-current": id === tab ? "page" : null, "data-focus-key": `tab:${id}`,
      }, t(`stats.tab.${id}`)))),
    h("div", { class: "stack stack--lg stats" }, body),
  ];
}

// --- Pièces communes

function tile(value, label, sub) {
  return h("div", { class: "stats-tile" },
    h("span", { class: "stats-tile__value" }, value),
    h("span", { class: "stats-tile__label" }, label),
    sub && h("span", { class: "muted small" }, sub));
}

function ratingValue(rating) {
  if (rating == null) return "—";
  return [number(rating), h("small", {}, ` ${t("stats.rating.of5")}`)];
}

function card(id, title, ...content) {
  return h("section", { class: "stats-card", "aria-labelledby": `stats-${id}` }, h("h2", { id: `stats-${id}` }, title), ...content);
}

const note = (text) => text && h("p", { class: "stats-note" }, text);

// Barres horizontales : le nom et le nombre sont du texte, la barre est décorative.
function hbars(rows, format = (value) => number(value, 0)) {
  const max = Math.max(1, ...rows.map((row) => row.count));
  return h("div", { class: "stats-hbars" }, rows.map((row) =>
    h("div", { class: "stats-hbar" },
      h("span", { class: "stats-hbar__name" }, row.name),
      h("span", { class: "stats-hbar__track", "aria-hidden": "true" },
        row.count > 0 && h("span", { class: "stats-hbar__fill", style: `width: ${(row.count / max) * 100}%` })),
      h("b", {}, format(row.count)))));
}

// Choix local à une carte (sans changer l'adresse) : marque le choix, puis redessine ce qui en dépend.
function localChoice(label, items, current, onChange) {
  const group = segmentedChoice(label, items, current, (id) => {
    for (const button of group.querySelectorAll('[role="radio"]')) {
      const on = button.dataset.value === id;
      button.setAttribute("aria-checked", String(on));
      button.tabIndex = on ? 0 : -1;
    }
    onChange(id);
  });
  return group;
}

// Liste dépliable : les premiers, puis « Voir les N ».
function moreList(rows, render, moreText) {
  const box = h("div", { class: "stack stack--xs" });
  let open = false;
  const draw = () => {
    const shown = open ? rows : rows.slice(0, SHOWN);
    box.replaceChildren(render(shown));
    if (rows.length > SHOWN) {
      box.append(h("button", {
        type: "button", class: "link-button link-button--small stats-more", "aria-expanded": String(open),
        onClick: () => { open = !open; draw(); box.querySelector(".stats-more")?.focus(); },
      }, open ? t("stats.less") : moreText));
    }
  };
  draw();
  return box;
}

// Colonnes (une ou deux séries) avec détail au toucher ou au survol, et le tableau des chiffres.
// columns : [{ label, axis, values: [n, …] }] ; series : [{ name, color }].
function columnsChart(columns, series, tipText, tableHead, format = (value) => number(value, 0)) {
  const max = Math.max(1, ...columns.flatMap((column) => column.values));
  const step = niceStep(max);
  const tip = h("div", { class: "stats-tip", hidden: true });
  const cols = h("div", { class: "stats-cols" },
    step <= max && h("span", { class: "stats-grid", style: `bottom: ${(step / max) * 100}%` }, h("em", {}, format(step))),
    columns.map((column) => h("div", { class: "stats-col" },
      column.values.map((value, index) => h("i", { style: `height: ${(value / max) * 100}%; background: ${series[index].color}` })))));
  // Étiquettes de l'axe : toutes s'il y en a peu, sinon une sur deux ou trois.
  const every = Math.ceil(columns.length / 12);
  const axis = h("div", { class: "stats-axis" }, columns.map((column, index) => h("span", {}, index % every === 0 ? column.axis : "")));
  const plot = h("div", { class: "stats-plot", "aria-hidden": "true" }, cols, axis, tip);
  const pick = (event) => {
    const box = cols.getBoundingClientRect();
    const index = Math.min(columns.length - 1, Math.max(0, Math.floor(((event.clientX - box.left) / box.width) * columns.length)));
    tip.textContent = tipText(columns[index]);
    tip.hidden = false;
    const center = ((index + 0.5) / columns.length) * box.width;
    tip.style.left = `${Math.max(0, Math.min(box.width - tip.offsetWidth, center - tip.offsetWidth / 2))}px`;
    for (const [i, col] of [...cols.querySelectorAll(".stats-col")].entries()) col.classList.toggle("stats-col--on", i === index);
  };
  plot.addEventListener("pointerdown", pick);
  plot.addEventListener("pointermove", (event) => event.pointerType === "mouse" && pick(event));
  plot.addEventListener("pointerleave", (event) => {
    if (event.pointerType !== "mouse") return;
    tip.hidden = true;
    for (const col of cols.querySelectorAll(".stats-col--on")) col.classList.remove("stats-col--on");
  });
  return [plot, numbersTable(tableHead, columns.map((column) => [column.label, ...column.values.map(format)]))];
}

function niceStep(max) {
  const raw = max * 0.6;
  const power = 10 ** Math.floor(Math.log10(Math.max(raw, 1)));
  const nice = [1, 2, 5, 10].map((m) => m * power).filter((n) => n <= raw);
  return nice.length ? nice[nice.length - 1] : Math.max(1, Math.round(raw));
}

function numbersTable(head, rows) {
  return h("details", { class: "stats-table" },
    h("summary", {}, t("stats.table.show")),
    h("table", {},
      h("thead", {}, h("tr", {}, head.map((cell) => h("th", { scope: "col" }, cell)))),
      h("tbody", {}, rows.map(([first, ...rest]) => h("tr", {}, h("th", { scope: "row" }, first), rest.map((cell) => h("td", {}, cell)))))));
}

const capitalize = (text) => text.charAt(0).toLocaleUpperCase() + text.slice(1);

// Colonnes d'une période : mois (« S », « septembre 2026 ») ou années.
function timeColumns(timeline, keys) {
  const month = timeline.unit === "month";
  const short = timeline.columns.length <= 3;
  return timeline.columns.map((column) => ({
    label: month ? capitalize(formatDay(`${column.key}-01`, { month: "long", year: "numeric" })) : column.key,
    axis: month ? formatDay(`${column.key}-01`, { month: short ? "short" : "narrow" }) : column.key,
    values: keys.map((key) => column[key]),
  }));
}

function legend(items) {
  return h("div", { class: "stats-legend" }, items.map((item) =>
    h("div", {}, h("span", { class: "stats-dot", style: `background: ${item.color}`, "aria-hidden": "true" }), h("span", {}, item.name), h("b", {}, number(item.count, 0)))));
}

function topList(rows, end) {
  return h("ol", { class: "stats-top" }, rows.map((row, index) =>
    h("li", {},
      h("a", { class: "stats-top__link", href: row.href },
        h("span", { class: "stats-rank", "aria-hidden": "true" }, String(index + 1)),
        h("span", { class: "stats-main" }, h("span", {}, row.title), row.sub && h("span", { class: "muted small" }, row.sub)),
        end(row)))));
}

// Nombre en fin de ligne : le chiffre à l'écran, la phrase entière pour les lecteurs d'écran.
function countEnd(count, text) {
  return h("span", { class: "strong" }, h("span", { "aria-hidden": "true" }, number(count, 0)), h("span", { class: "visually-hidden" }, text));
}

function stars(value) {
  return h("span", { class: "stats-stars", role: "img", "aria-label": t("stats.rating.aria", { value: number(value) }) }, starIcons(value));
}

// --- Cave

const GROUP_COLORS = Object.fromEntries(GROUPS.map((group) => [group, `var(--stats-${group})`]));

function itemSub(item) {
  const where = item.appellation || item.region || item.country;
  return [typeText(item), where].filter(Boolean).join(" · ");
}

async function cellarTab(query, period, periodChoice, go) {
  const type = query.get("type") || null;
  const data = await getCellarStats({ household: query.get("foyer"), period, type, day: todayIso() });
  if (!data.household) {
    return [periodChoice, h("p", { class: "card empty" }, t("stats.cellar.no_household"))];
  }
  const typeLink = data.type ? `&type=${data.type}` : "";
  const typeChips = data.types.length > 1 && h("div", { class: "filter-row", role: "group", "aria-label": t("stats.type") },
    [null, ...data.types].map((id) => h("button", {
      type: "button", class: "filter-chip filter-chip--tap", "aria-pressed": String(data.type === id), "data-focus-key": `type:${id}`,
      onClick: () => go({ type: id }),
    }, id ? t(`cellar.type.${id}`) : t("stats.type.all"))));
  const filters = h("div", { class: "stack stack--sm" },
    h("div", { class: "cellar-summary" }, householdButton(data, data.household, `${BASE}?onglet=cave&periode=${period}`)),
    typeChips, periodChoice);
  if (!data.bottles && !data.out.total && !data.timeline.bought) {
    return [filters, h("p", { class: "card empty" }, t("stats.cellar.empty"))];
  }
  const during = t(`stats.during.${period}`);
  const outParts = ["drunk", "gifted", "broken"].filter((s) => data.out[s]).map((s) => tn(`stats.cellar.out.${s}`, data.out[s], { n: data.out[s] }));

  const groups = data.groups.map((g) => ({ name: t(`stats.group.${g.group}`), count: g.count, color: GROUP_COLORS[g.group], group: g.group }));
  const red = data.groups.find((g) => g.group === "red")?.count ?? 0;
  const contents = data.bottles > 0 && card("contents", t("stats.cellar.contents"),
    h("div", { class: "stats-bar", "aria-hidden": "true" }, groups.map((g) => h("span", { style: `flex: ${g.count}; background: ${g.color}` }))),
    legend(groups),
    note([tn("stats.bottles", data.bottles, { n: number(data.bottles, 0) }), red && groups.length > 1 && t("stats.cellar.contents.red", { pct: Math.round((red / data.bottles) * 100) })].filter(Boolean).join(" · ")));

  const windowTotal = WINDOWS.reduce((sum, w) => sum + data.windows[w.id], 0);
  const keeping = (windowTotal > 0 || data.window_unknown > 0) && card("window", t("stats.window.title"),
    windowTotal > 0 && h("div", { class: "group" }, WINDOWS.filter((w) => data.windows[w.id] > 0).map((w) =>
      h("a", { class: "row row--link", href: `#/cave?foyer=${data.household.id}&fenetre=${w.id}${typeLink}` },
        h("span", { class: "module-icon module-icon--on" }, icon(w.icon)),
        h("span", { class: "row__main row__main--col" },
          h("span", { class: "row__title" }, t(`stats.window.${w.id}`)),
          h("span", { class: "muted small" }, w.id === "ending" ? tn("stats.window.ending.sub", data.alert_months, { n: data.alert_months }) : t(`stats.window.${w.id}.sub`))),
        h("span", { class: `stats-chip stats-chip--${w.tone}` }, number(data.windows[w.id], 0)),
        icon("chev-r", "icon muted")))),
    data.window_unknown > 0 && note(tn("stats.window.unknown", data.window_unknown, { n: number(data.window_unknown, 0) })));

  const buy = { name: t("stats.series.bought"), color: "var(--stats-buy)" };
  const out = { name: t("stats.series.out"), color: "var(--stats-out)" };
  const spend = { name: t("stats.series.spent"), color: "var(--stats-buy)" };
  const flow = h("div", { class: "stack stack--sm" });
  const flowParts = {
    euros: () => [
      columnsChart(timeColumns(data.timeline, ["spent"]), [spend],
        (c) => t("stats.cellar.tip.spent", { when: c.label, amount: euros(c.values[0], 0) }),
        [t("stats.table.when"), spend.name], (amount) => euros(amount, 0)),
      h("p", { class: "stats-sum" },
        h("b", {}, euros(data.timeline.spent, 0)), " ", t("stats.cellar.spent", { period: during }), " · ",
        t(`stats.cellar.spent.mean.${data.timeline.unit}`, { amount: euros(data.timeline.spent / data.timeline.columns.length, 0) })),
      note(t("stats.cellar.spent.note")),
    ],
    bottles: () => [
      columnsChart(timeColumns(data.timeline, ["bought", "out"]), [buy, out],
        (c) => t("stats.cellar.tip", { when: c.label, bought: number(c.values[0], 0), out: number(c.values[1], 0) }),
        [t("stats.table.when"), buy.name, out.name]),
      legend([{ ...buy, count: data.timeline.bought }, { ...out, count: data.timeline.out }]),
      data.timeline.gifts > 0 && note(tn("stats.cellar.timeline.gifts", data.timeline.gifts, { n: number(data.timeline.gifts, 0) })),
      note(t("stats.cellar.timeline.note")),
    ],
  };
  const drawFlow = (measure) => flow.replaceChildren(...flowParts[measure]().flat().filter(Boolean));
  drawFlow("bottles");
  // En euros : les achats seuls, d'où le choix seulement si un prix est connu sur la période.
  const timeline = card("timeline", t(`stats.cellar.timeline.${data.timeline.unit}`),
    data.timeline.spent_bottles > 0 && localChoice(t("stats.cellar.measure"),
      ["bottles", "euros"].map((id) => ({ id, content: t(`stats.cellar.measure.${id}`) })), "bottles", drawFlow),
    flow);

  const countries = (data.countries.length > 0 || data.no_country > 0) && card("countries", t("stats.cellar.countries"),
    data.countries.length > 0 && moreList(data.countries, (rows) => hbars(rows), t("stats.cellar.countries.more", { n: data.countries.length })),
    data.no_country > 0 && note(tn("stats.cellar.no_country", data.no_country, { n: number(data.no_country, 0) })));

  const vintageColumns = data.vintages.map((v) => ({
    label: v.older ? t("stats.vintage.older", { year: v.year }) : String(v.year),
    axis: v.older ? t("stats.vintage.older", { year: v.year }) : String(v.year).slice(2),
    values: [v.count],
  }));
  const vintages = (data.vintages.length > 0 || data.no_vintage > 0) && card("vintages", t("stats.cellar.vintages"),
    data.vintages.length > 0 && columnsChart(vintageColumns, [{ color: "var(--color-accent)" }],
      (c) => `${c.label} · ${tn("stats.bottles", c.values[0], { n: number(c.values[0], 0) })}`, [t("stats.cellar.vintage"), t("stats.table.bottles")]),
    data.no_vintage > 0 && note(tn("stats.cellar.no_vintage", data.no_vintage, { n: number(data.no_vintage, 0) })));

  const p = data.prices;
  const bands = p.bands.map((count, index) => ({ name: t(`stats.price.band.${index}`), count }));
  const prices = data.bottles > 0 && card("prices", t("stats.cellar.prices"),
    p.mean == null ? note(t("stats.price.none")) : [
      h("div", { class: "stats-figures" },
        h("div", {}, h("span", { class: "strong" }, euros(p.mean)), h("span", { class: "muted small" }, t("stats.price.mean"))),
        h("div", {}, h("span", { class: "strong" }, euros(p.median)), h("span", { class: "muted small" }, t("stats.price.median"))),
        h("a", { href: `#/cave/${p.dearest.id}` }, h("span", { class: "strong" }, euros(p.max)), h("span", { class: "muted small" }, t("stats.price.max")))),
      hbars(bands),
      note(t("stats.price.note")),
    ]);

  const value = data.priced > 0 && valueCard(data);

  const best = data.best.length > 0 && card("best", t("stats.cellar.best"),
    topList(data.best.map((item) => ({ ...item, title: itemTitle(item), sub: itemSub(item), href: `#/cave/${item.id}` })), (row) => stars(row.rating)),
    note(t("stats.cellar.best.note")));
  const most = data.most_drunk.length > 0 && card("most", t("stats.cellar.most"),
    topList(data.most_drunk.map((item) => ({ ...item, title: itemTitle(item), sub: itemSub(item), href: `#/cave/${item.id}` })),
      (row) => countEnd(row.count, tn("stats.cellar.most.count", row.count, { n: row.count }))),
    note(t("stats.cellar.most.note")));

  return [
    filters,
    h("div", { class: "stats-tiles" },
      tile(number(data.bottles, 0), tn("stats.cellar.bottles", data.bottles),
        [tn("stats.cellar.refs", data.references, { n: number(data.references, 0) }), data.opened > 0 && tn("stats.cellar.opened", data.opened, { n: data.opened })].filter(Boolean).join(" · ")),
      tile(euros(data.paid, 0), t("stats.cellar.paid"),
        [data.priced ? tn("stats.cellar.priced", data.priced, { n: number(data.priced, 0) }) : t("stats.price.none.short"),
          data.gifts > 0 && tn("stats.cellar.gifts", data.gifts, { n: number(data.gifts, 0) })].filter(Boolean).join(" · ")),
      tile(number(data.out.total, 0), tn("stats.cellar.out", data.out.total, { period: during }), outParts.join(" · ")),
      tile(ratingValue(data.rating), t("stats.rating.label"), data.ratings ? tn("stats.cellar.ratings", data.ratings, { n: data.ratings }) : t("stats.rating.none"))),
    contents, keeping, timeline, countries, vintages, prices, value, best, most,
  ];
}

// Valeur de la cave : le total payé pour les bouteilles en cave, par type ou par emplacement.
function valueCard(data) {
  const placeName = (row) => (row.place_id == null ? t("stats.value.no_place") : `${row.room} › ${row.name}`);
  const rows = {
    groups: data.value.groups.filter((row) => row.value > 0).map((row) => ({ name: t(`stats.group.${row.group}`), count: row.value })),
    places: data.value.places.filter((row) => row.value > 0).map((row) => ({ name: placeName(row), count: row.value })),
  };
  const bars = h("div", { class: "stats-value" });
  const draw = (by) => bars.replaceChildren(
    moreList(rows[by], (shown) => hbars(shown, (amount) => euros(amount, 0)), t("stats.value.more", { n: rows[by].length })));
  draw("groups");
  // Par emplacement : seulement si au moins une bouteille est rangée quelque part.
  const placed = data.value.places.some((row) => row.place_id != null);
  const unpriced = data.bottles - data.priced;
  return card("value", t("stats.value.title"),
    h("p", { class: "stats-sum" }, h("b", {}, euros(data.paid, 0)), " ", tn("stats.value.total", data.priced, { n: number(data.priced, 0) })),
    placed && localChoice(t("stats.value.by"), ["groups", "places"].map((id) => ({ id, content: t(`stats.value.by.${id}`) })), "groups", draw),
    bars,
    note([t("stats.value.note"), unpriced > 0 && tn("stats.value.unpriced", unpriced, { n: number(unpriced, 0) })].filter(Boolean).join(" ")));
}

// --- Recettes

async function recipesTab(query, period, periodChoice, go) {
  const scope = query.get("qui") === "famille" ? "family" : "me";
  const data = await getRecipeStats({ scope, period, day: todayIso() });
  const who = segmentedChoice(
    t("stats.who"),
    ["me", "family"].map((id) => ({ id, content: t(`stats.who.${id}`) })),
    scope,
    (id) => go({ qui: id === "family" ? "famille" : null }),
  );
  const filters = h("div", { class: "stack stack--sm" }, who, periodChoice);
  if (!data.recipes) return [filters, h("p", { class: "card empty" }, t("stats.recipes.empty"))];
  const during = t(`stats.during.${period}`);
  const category = (id) => t(`category.${id || "other"}`);
  const day = (iso) => formatDay(iso, { day: "numeric", month: "short", year: iso.slice(0, 4) === todayIso().slice(0, 4) ? undefined : "numeric" });

  const cookedSeries = { name: t("stats.series.cooked"), color: "var(--color-accent)" };
  const timeline = card("cooked", t(`stats.recipes.timeline.${data.timeline.unit}`),
    columnsChart(timeColumns(data.timeline, ["cooked"]), [cookedSeries],
      (c) => `${c.label} · ${tn("stats.times", c.values[0], { n: number(c.values[0], 0) })}`, [t("stats.table.when"), cookedSeries.name]));

  const most = card("most-cooked", t("stats.recipes.most"),
    data.most_cooked.length
      ? topList(data.most_cooked.map((r) => ({
        ...r, href: `#/recettes/${r.id}`,
        sub: [category(r.category), r.last_cooked && t("stats.recipes.last", { date: day(r.last_cooked) })].filter(Boolean).join(" · "),
      })), (row) => countEnd(row.count, tn("stats.times", row.count, { n: row.count })))
      : note(t("stats.empty.period")));

  const forgotten = data.favorites > 0 && card("forgotten", t("stats.recipes.forgotten"),
    h("p", { class: "muted small stats-intro" }, t(`stats.recipes.forgotten.intro.${scope}`)),
    data.forgotten.length
      ? moreList(data.forgotten, (rows) => h("div", { class: "group" }, rows.map((r) =>
        h("a", { class: "row row--link", href: `#/recettes/${r.id}` },
          h("span", { class: "row__main row__main--col" },
            h("span", { class: "row__title" }, r.title),
            h("span", { class: "muted small" }, r.last_cooked ? t("stats.recipes.last.cap", { date: day(r.last_cooked) }) : t("stats.recipes.never.added", { date: day(r.created_at) }))),
          icon("chev-r", "icon muted")))), t("stats.more", { n: data.forgotten.length }))
      : note(t("stats.recipes.forgotten.none")));

  const categories = card("categories", t("stats.recipes.categories"), hbars(data.categories.map((c) => ({ name: category(c.category), count: c.count }))));
  const tags = data.tags.length > 0 && card("tags", t("stats.recipes.tags"),
    h("ul", { class: "stats-tags" }, data.tags.slice(0, 12).map((tag) => h("li", { class: "filter-chip" }, `${tag.tag} · ${number(tag.count, 0)}`))),
    data.tags.length > 12 && note(t("stats.recipes.tags.more", { n: data.tags.length })));
  const origins = card("origins", t("stats.recipes.origins"),
    hbars(["site", "hand", "paste", "scan"].map((id) => ({ name: t(`stats.origin.${id}`), count: data.origins[id] }))),
    data.sites.length > 0 && note(t("stats.recipes.sites", { list: data.sites.map((s) => `${s.site} (${number(s.count, 0)})`).join(", ") })));
  const times = card("times", t("stats.recipes.times"),
    hbars(data.times.map((count, index) => ({ name: t(`stats.time.band.${index}`), count }))),
    note([t("stats.recipes.times.note"), data.no_time > 0 && tn("stats.recipes.no_time", data.no_time, { n: data.no_time })].filter(Boolean).join(" ")));

  return [
    filters,
    h("div", { class: "stats-tiles" },
      tile(number(data.recipes, 0), tn("stats.recipes.count", data.recipes), tn(`stats.recipes.added.${scope}`, data.added, { n: data.added, period: during })),
      tile(number(data.cooked, 0), tn("stats.recipes.cooked", data.cooked), tn("stats.recipes.distinct", data.cooked_recipes, { n: data.cooked_recipes })),
      tile(number(data.favorites, 0), tn("stats.recipes.favorites", data.favorites), data.favorites_never ? tn("stats.recipes.never", data.favorites_never, { n: data.favorites_never }) : null),
      tile(ratingValue(data.rating), t("stats.rating.label"), data.rated ? tn("stats.recipes.rated", data.rated, { n: data.rated }) : t("stats.rating.none"))),
    timeline, most, forgotten, categories, tags, origins, times,
  ];
}
