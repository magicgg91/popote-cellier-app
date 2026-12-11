// Réglages › À propos › Quoi de neuf : une section par publication, titrée par sa date, la plus récente en haut.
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

// Une section par entrée du journal : deux publications d'un même jour restent séparées.
function release(entry) {
  const id = `release-${entry.version}`;
  return h(
    "section",
    { class: "release", "aria-labelledby": id },
    h("div", { class: "release__head" }, h("h2", { id }, day(entry.date))),
    h("ul", { class: "group release__items" }, entry.items.map(line)),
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
        ? data.entries.map(release)
        : h("p", { class: "muted" }, t("changelog.empty")),
    ),
  ];
}
