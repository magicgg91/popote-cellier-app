// Réglages › À propos › Quoi de neuf : une section par mise à jour, la plus récente en haut.
// L'admin voit en tête ce qu'apportera la prochaine version publiée.
import { checkChangelogNext, getChangelog, getChangelogNext } from "../api.js";
import { rememberChangelog } from "../changelog.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLanguage, getLocale, t } from "../i18n.js";
import { settingsHead, since } from "./settings.js";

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

function release(entry, installed) {
  return h(
    "section",
    { class: "release", "aria-labelledby": `release-${entry.version}` },
    h(
      "div",
      { class: "release__head" },
      h("h2", { id: `release-${entry.version}` }, day(entry.date)),
      h("span", { class: "muted small" }, t("changelog.version", { n: entry.version })),
      entry.version === installed && h("span", { class: "badge badge--success" }, t("changelog.yours")),
    ),
    h("ul", { class: "group release__items" }, entry.items.map(line)),
  );
}

// Admin : bloc « Prochaine version ». Rien n'est montré si la vérification est coupée ou en développement.
function nextRelease() {
  const box = h("section", { class: "next", "aria-labelledby": "changelog-next", hidden: true });
  const show = (next, checking = false) => {
    if (["disabled", "dev"].includes(next.status)) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const words = { available: "changelog.next.hint", none: "changelog.next.none", unknown: "changelog.next.unknown" };
    const status = checking ? t("changelog.next.checking") : t(words[next.status] ?? words.unknown);
    const items = next.status === "available" && !checking ? next.entries.flatMap((entry) => entry.items) : [];
    replaceChildren(
      box,
      h("h2", { id: "changelog-next" }, t("changelog.next.title")),
      h("p", { class: "muted small", "aria-live": "polite" }, status, next.checked_at && !checking ? ` · ${since(next.checked_at)}` : ""),
      items.length > 0 && h("ul", {}, items.map(line)),
      h(
        "button",
        {
          type: "button",
          class: "btn btn--secondary",
          disabled: checking,
          onClick: async () => {
            show(next, true);
            try {
              show(await checkChangelogNext());
            } catch {
              show({ status: "unknown", entries: [] });
            }
          },
        },
        t("changelog.next.check"),
      ),
    );
  };
  getChangelogNext().then(show, () => show({ status: "unknown", entries: [] }));
  return box;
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
      profile.user.is_admin && nextRelease(),
      data.entries.length
        ? data.entries.map((entry) => release(entry, data.installed))
        : h("p", { class: "muted" }, t("changelog.empty")),
    ),
  ];
}
