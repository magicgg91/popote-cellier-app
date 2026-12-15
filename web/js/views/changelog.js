// Réglages › À propos › Quoi de neuf : une section par publication, titrée par sa date, la plus récente en haut.
import { getChangelog, getUpcomingChangelog } from "../api.js";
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
// L'administrateur voit « Votre version » sur la plus récente installée.
function release(entry, mine = false) {
  const id = `release-${entry.version}`;
  return h(
    "section",
    { class: "release", "aria-labelledby": id },
    h(
      "div",
      { class: "release__head" },
      h("h2", { id }, day(entry.date)),
      mine && h("span", { class: "kind kind--mine" }, icon("check"), t("changelog.mine")),
    ),
    h("ul", { class: "group release__items" }, entry.items.map(line)),
  );
}

// Admin : ce qu'apporte la dernière image publiée, pas encore installée, en tête.
function upcoming(entries) {
  return h(
    "section",
    { class: "release", "aria-labelledby": "release-upcoming" },
    h(
      "div",
      { class: "release__head" },
      h("h2", { id: "release-upcoming" }, t("changelog.upcoming")),
      h("span", { class: "kind kind--soon" }, icon("clock"), t("changelog.upcoming.chip")),
    ),
    h("ul", { class: "group release__items release__items--soon" }, entries.flatMap((entry) => entry.items).map(line)),
  );
}

async function showUpcoming(stack) {
  try {
    const data = await getUpcomingChangelog();
    if (data.status === "available" && data.entries?.length && stack.isConnected) stack.prepend(upcoming(data.entries));
  } catch {
    // Hors ligne ou GitHub muet : la page reste celle de la version installée.
  }
}

export async function changelogView({ profile }) {
  const data = await getChangelog();
  const admin = Boolean(profile.user?.is_admin);
  // Page ouverte : bandeau et pastilles disparaissent, sur tous les appareils.
  if (data.latest > (profile.changelog?.seen ?? 0)) rememberChangelog(profile, { seen: data.latest });
  const stack = h(
    "div",
    { class: "stack" },
    data.entries.length
      ? data.entries.map((entry, index) => release(entry, admin && index === 0))
      : h("p", { class: "muted" }, t("changelog.empty")),
  );
  // Sans attendre : la réponse de GitHub peut tarder, la page s'affiche tout de suite.
  if (admin) showUpcoming(stack);
  return [settingsHead(t("changelog.title"), "#/reglages/apropos"), stack];
}
