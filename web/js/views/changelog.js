// Réglages › À propos › Quoi de neuf : une section par jour de mise à jour, le plus récent en haut.
import { getChangelog } from "../api.js";
import { rememberChangelog } from "../changelog.js";
import { h, icon } from "../dom.js";
import { getLanguage, getLocale, t } from "../i18n.js";
import { settingsHead } from "./settings.js";

const KINDS = { new: "sparkle", better: "arrow-up", fix: "wrench" };

function kindChips(item) {
  return h(
    "span",
    { class: "release__chips" },
    h("span", { class: `kind kind--${item.kind}` }, icon(KINDS[item.kind] ?? "info"), t(`changelog.kind.${item.kind}`)),
    item.admin && h("span", { class: "kind kind--admin" }, icon("shield"), t("changelog.admin")),
  );
}

const itemText = (item) => (getLanguage() === "en" ? item.en : item.fr);

function line(item) {
  return h("li", {}, kindChips(item), h("span", {}, itemText(item)));
}

function day(iso) {
  // Midi UTC : la date reste la même quel que soit le fuseau.
  return new Intl.DateTimeFormat(getLocale(), { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(`${iso}T12:00:00Z`));
}

// Une section par jour : les mises à jour d'un même jour sont regroupées, sans numéro.
function byDay(entries) {
  const days = [];
  for (const entry of entries) {
    const last = days[days.length - 1];
    if (last && last.date === entry.date) last.items.push(...entry.items);
    else days.push({ date: entry.date, items: [...entry.items] });
  }
  return days;
}

function release(group) {
  const id = `release-${group.date}`;
  return h(
    "section",
    { class: "release", "aria-labelledby": id },
    h("div", { class: "release__head" }, h("h2", { id }, day(group.date))),
    h("ul", { class: "group release__items" }, group.items.map(line)),
  );
}

export async function changelogView({ profile }) {
  const data = await getChangelog();
  // Page ouverte : bandeau et pastilles disparaissent, sur tous les appareils.
  if (data.latest > (profile.changelog?.seen ?? 0)) rememberChangelog(profile, { seen: data.latest });
  return [
    settingsHead(t("changelog.title"), "#/reglages/apropos"),
    h(
      "div",
      { class: "stack" },
      data.entries.length
        ? byDay(data.entries).map(release)
        : h("p", { class: "muted" }, t("changelog.empty")),
    ),
  ];
}
