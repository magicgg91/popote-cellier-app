// Compléter un vin avec GrapeMinds, à la demande : la référence du foyer si elle existe
// (aucune requête), sinon une recherche, le choix du bon vin par la personne, puis les
// champs à reprendre, cochés un par un. Une saisie de la personne n'est jamais remplacée d'office.
import { fetchWine, fetchWinePeriod, searchWine, wineReference } from "../api.js";
import { cellarErrorText, number } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { formatDay, sheet } from "../recipe-ui.js";

const RETRY_SECONDS = 30;
const RETRIES = 3;

// Ce que la fiche (ou le brouillon) a déjà pour un champ proposé.
function hasValue(current, field) {
  const d = current.details ?? {};
  switch (field) {
    case "region":
    case "country":
      return Boolean(current[field]);
    case "color":
      return Boolean(current.color ?? d.color);
    case "grapes":
      return Boolean(d.grapes?.length);
    case "flavor":
      return Boolean(d.flavor && Object.keys(d.flavor).length);
    case "window":
      return Boolean(d.drink_from || d.drink_until);
    default:
      return Boolean(d[field]);
  }
}

// Même valeur que la fiche : rien à proposer pour ce champ.
function sameValue(current, field, value) {
  const d = current.details ?? {};
  const norm = (text) => String(text ?? "").trim().toLowerCase();
  switch (field) {
    case "region":
    case "country":
      return norm(current[field]) === norm(value);
    case "color":
      return (current.color ?? d.color) === value;
    case "grapes":
      return (d.grapes ?? []).map(norm).join("|") === value.map(norm).join("|");
    case "flavor":
      return JSON.stringify(d.flavor ?? {}) === JSON.stringify(value);
    case "window":
      return (d.drink_from ?? null) === (value.drink_from ?? null) && (d.drink_until ?? null) === (value.drink_until ?? null);
    default:
      return norm(d[field]) === norm(value);
  }
}

function preview(field, value) {
  switch (field) {
    case "color":
      return t(`cellar.color.short.${value}`);
    case "grapes":
      return value.join(", ");
    case "flavor":
      return Object.entries(value).map(([key, level]) => `${t(`cellar.flavor.${key}`)} ${level}/5`).join(" · ");
    case "window": {
      const years = value.drink_from && value.drink_until
        ? t("cellar.window.range", { from: value.drink_from, until: value.drink_until })
        : value.drink_from ? t("cellar.window.from", { from: value.drink_from }) : t("cellar.window.until", { until: value.drink_until });
      return value.note ? `${years} · ${value.note}` : years;
    }
    default: {
      const text = String(value);
      return text.length > 140 ? `${text.slice(0, 140)}…` : text;
    }
  }
}

function quotaText(key) {
  if (!key?.set) return "";
  return t("cellar.grapeminds.quota", { remaining: number(key.remaining, 0), quota: number(key.quota, 0) });
}

// onApply(fields, proposal) : la personne a validé ; renvoie vrai si c'est enregistré (ou repris dans le brouillon).
export function grapeMindsSheet({ household, name, producer, vintage, current, onApply }) {
  const body = h("div", { class: "stack", "aria-live": "polite" });
  const dialog = sheet(t("cellar.grapeminds.title"), body);
  const status = (text, tone = "") => h("p", { class: `notice ${tone}`.trim(), role: "status" }, text);
  let retries = 0;

  const busy = (text) => replaceChildren(body, h("p", { class: "loading muted", role: "status" }, text));
  const failed = (error, again) =>
    replaceChildren(body, status(cellarErrorText(error), "notice--warn"), again && h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: again }, t("common.retry")));

  async function start() {
    busy(t("cellar.grapeminds.looking"));
    try {
      const result = await wineReference(household, name, producer, vintage);
      if (result.reference) showProposal(result.reference, result.proposal, result.key, false);
      else askSearch(result.key);
    } catch (error) {
      failed(error, start);
    }
  }

  function askSearch(key) {
    const query = [producer, name].filter(Boolean).join(" ");
    if (!key.set) {
      replaceChildren(
        body,
        h("p", {}, t("cellar.grapeminds.unknown")),
        status(t("cellar.grapeminds.no_key")),
        h("a", { class: "btn btn--secondary btn--block", href: "#/reglages/connexions?grapeminds", onClick: () => dialog.close() }, t("cellar.grapeminds.add_key")),
      );
      return;
    }
    replaceChildren(
      body,
      h("p", {}, t("cellar.grapeminds.unknown")),
      h("p", { class: "muted small" }, t("cellar.grapeminds.cost")),
      h("p", { class: "muted small" }, quotaText(key)),
      query.trim().length < 3
        ? status(t("cellar.error.grapeminds_query_short"), "notice--warn")
        : h("button", { type: "button", class: "btn btn--primary btn--block", disabled: key.remaining < 2, onClick: search }, icon("search"), t("cellar.grapeminds.search", { query })),
      key.remaining < 2 && status(t("cellar.error.grapeminds_quota"), "notice--warn"),
    );
  }

  async function search() {
    busy(t("cellar.grapeminds.searching"));
    try {
      const result = await searchWine(household, producer, name);
      if (result.reference) {
        const again = await wineReference(household, name, producer, vintage);
        showProposal(again.reference, again.proposal, again.key, false);
      } else showCandidates(result.candidates, result.key);
    } catch (error) {
      failed(error, search);
    }
  }

  function showCandidates(candidates, key) {
    if (!candidates.length) {
      replaceChildren(body, status(t("cellar.grapeminds.none"), "notice--warn"), h("p", { class: "muted small" }, t("cellar.grapeminds.none.hint")), h("p", { class: "muted small" }, quotaText(key)));
      return;
    }
    let chosen = candidates[0].id;
    const choose = h("button", { type: "button", class: "btn btn--primary btn--block" }, t("cellar.grapeminds.this_one"));
    choose.addEventListener("click", () => fetchChosen(chosen));
    replaceChildren(
      body,
      h("p", {}, t("cellar.grapeminds.pick")),
      h(
        "div",
        { class: "stack stack--xs", role: "radiogroup", "aria-label": t("cellar.grapeminds.pick") },
        candidates.map((candidate, index) =>
          h("label", { class: "option option--tall" },
            h("input", { type: "radio", name: "gm-candidate", value: String(candidate.id), checked: index === 0, onChange: () => (chosen = candidate.id) }),
            h("span", { class: "row__main row__main--col" },
              h("span", { class: "row__title" }, candidate.name),
              h("span", { class: "muted small" }, [candidate.producer, candidate.color && t(`cellar.color.short.${candidate.color}`)].filter(Boolean).join(" · "))))),
      ),
      h("p", { class: "muted small" }, t("cellar.grapeminds.pick.cost")),
      choose,
      h("p", { class: "muted small" }, quotaText(key)),
    );
  }

  async function fetchChosen(wineId) {
    busy(t("cellar.grapeminds.fetching"));
    try {
      const result = await fetchWine(household, producer, name, wineId, vintage);
      showProposal(result.reference, result.proposal, result.key, result.generating);
    } catch (error) {
      failed(error, () => fetchChosen(wineId));
    }
  }

  async function askPeriod() {
    retries += 1;
    busy(t("cellar.grapeminds.period.asking"));
    try {
      const result = await fetchWinePeriod(household, producer, name, vintage);
      showProposal(result.reference, result.proposal, result.key, result.generating);
    } catch (error) {
      failed(error, null);
    }
  }

  function periodBlock(reference, key, generating) {
    if (reference.data.period) return null;
    if (!key?.set) return h("p", { class: "muted small" }, t("cellar.grapeminds.period.missing"));
    if (generating && retries < RETRIES) {
      const button = h("button", { type: "button", class: "btn btn--secondary btn--fit", disabled: true, onClick: askPeriod });
      let left = RETRY_SECONDS;
      const tick = () => {
        if (!button.isConnected && left < RETRY_SECONDS) return;
        button.textContent = left > 0 ? t("cellar.grapeminds.period.wait", { n: left }) : t("cellar.grapeminds.period.retry");
        button.disabled = left > 0;
        if (left > 0) {
          left -= 1;
          setTimeout(tick, 1000);
        }
      };
      tick();
      return h("div", { class: "stack stack--xs" }, status(t("cellar.grapeminds.period.generating")), button);
    }
    return h("div", { class: "stack stack--xs" },
      h("p", { class: "muted small" }, t("cellar.grapeminds.period.missing")),
      h("button", { type: "button", class: "btn btn--ghost btn--fit", disabled: key.remaining < 1, onClick: askPeriod }, t("cellar.grapeminds.period.ask")));
  }

  function showProposal(reference, proposal, key, generating) {
    const fields = Object.keys(proposal).filter((field) => !sameValue(current, field, proposal[field]));
    // Cochés d'office : les champs encore vides. Une saisie existante n'est remplacée que si la personne coche.
    const picked = new Set(fields.filter((field) => !hasValue(current, field)));
    const list = h("div", { class: "group" });
    const apply = h("button", { type: "button", class: "btn btn--primary btn--block" });
    const draw = () => {
      replaceChildren(list, fields.map((field) => {
        const box = h("button", {
          type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(picked.has(field)),
          "aria-label": t("cellar.grapeminds.take", { field: t(`cellar.grapeminds.field.${field}`) }),
          onClick: () => {
            if (picked.has(field)) picked.delete(field);
            else picked.add(field);
            draw();
          },
        }, icon("check", "icon--sm"));
        return h("div", { class: picked.has(field) ? "pick-row" : "pick-row pick-row--off" }, box,
          h("span", { class: "row__main row__main--col gm-field" },
            h("span", { class: "row__title" }, t(`cellar.grapeminds.field.${field}`)),
            h("span", { class: "muted small" }, preview(field, proposal[field])),
            hasValue(current, field) && h("span", { class: "small warn-text" }, t("cellar.grapeminds.replaces"))));
      }));
      apply.disabled = picked.size === 0;
      apply.textContent = picked.size ? t("cellar.grapeminds.apply", { n: picked.size }) : t("cellar.grapeminds.apply.none");
    };
    apply.addEventListener("click", async () => {
      apply.disabled = true;
      const ok = await onApply([...picked], proposal);
      if (ok) dialog.close();
      else apply.disabled = false;
    });
    const when = reference.enriched_at ? formatDay(reference.enriched_at.slice(0, 10), { day: "numeric", month: "long", year: "numeric" }) : "";
    replaceChildren(
      body,
      h("p", { class: "notice notice--success", role: "status" }, icon("check"),
        h("span", {}, t("cellar.grapeminds.known", { name: reference.data.name || name, who: reference.enriched_by || "—", date: when }))),
      fields.length ? [h("p", {}, t("cellar.grapeminds.choose")), list] : h("p", { class: "muted" }, t("cellar.grapeminds.nothing")),
      periodBlock(reference, key, generating),
      fields.length > 0 && apply,
      h("p", { class: "muted small" }, t("cellar.grapeminds.source")),
    );
    draw();
  }

  start();
  return dialog;
}
