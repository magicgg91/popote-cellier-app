// Administration › Réglages › Restaurer depuis une archive : choix de l'archive, aperçu,
// confirmation, fin ; et retour en arrière avec une copie de la base gardée 30 jours.
import { ApiError, discardRestoreUpload, getRestore, restoreArchive, revertRestore, uploadRestore } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLocale, t, tn } from "../i18n.js";
import { refreshOfflineData } from "../offline.js";
import { confirmAction } from "../recipe-ui.js";
import { settingsHead as head } from "./settings.js";

const ADMIN_SETTINGS = "#/reglages/comptes?onglet=reglages";
export const RESTORE_PAGE = "#/reglages/comptes/restauration";

export function restoreRow() {
  return h(
    "a",
    { class: "row row--link", href: RESTORE_PAGE },
    h("span", { class: "module-icon module-icon--on" }, icon("export")),
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("restore.row")), h("span", { class: "muted small" }, t("restore.row.hint"))),
    icon("chev-r", "muted"),
  );
}

const megabytes = (size) =>
  new Intl.NumberFormat(getLocale(), { style: "unit", unit: "megabyte", unitDisplay: "short", maximumFractionDigits: size < 10e6 ? 1 : 0 }).format(size / 1e6);
const day = (iso, options = { day: "numeric", month: "long", year: "numeric" }) => new Intl.DateTimeFormat(getLocale(), options).format(new Date(iso));
const moment = (iso) => day(iso, { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
const list = (names) => new Intl.ListFormat(getLocale(), { style: "long", type: "conjunction" }).format(names);

function errorText(error) {
  const code = error instanceof ApiError ? error.detail?.code : null;
  return ["archive_invalid", "version_unsupported", "not_family", "archive_too_large", "archive_missing", "backup_missing"].includes(code)
    ? t(`restore.error.${code}`)
    : t("error.save");
}

// Contenu sous forme de phrase : « 85 recettes, 2 foyers, 240 produits, 497 bouteilles et 612 photos ».
function contentText(counts) {
  const parts = ["recipes", "households", "products", "bottles", "photos"]
    .filter((key) => counts[key] != null)
    .map((key) => tn(`restore.count.${key}`, counts[key], { n: counts[key] }));
  return list(parts);
}

function fileCard(file, sub, action) {
  return h(
    "div",
    { class: "card row restore-file" },
    h("span", { class: "module-icon module-icon--on" }, icon("export")),
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title restore-file__name" }, file.name), h("span", { class: "muted small" }, sub)),
    action,
  );
}

function figures(counts) {
  const line = (key, value) => h("div", { class: "restore-figures__line" }, h("dt", { class: "muted" }, t(`restore.figure.${key}`)), h("dd", {}, value));
  return h(
    "dl",
    { class: "restore-figures" },
    line("recipes", counts.recipes),
    line("households", counts.households),
    line("stock", tn("restore.count.products", counts.products, { n: counts.products })),
    line("cellar", tn("restore.count.bottles", counts.bottles, { n: counts.bottles })),
    line("photos", counts.photos),
    line("users", counts.users),
  );
}

function accountRows(accounts) {
  const person = (glyph, title, sub) =>
    h("div", { class: "restore-person" }, h("span", { class: "module-icon module-icon--on", "aria-hidden": "true" }, icon(glyph)), h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, title), h("span", { class: "muted small" }, sub)));
  const created = accounts.filter((a) => a.status === "created");
  return [
    ...accounts.filter((a) => a.status !== "created").map((a) => person("user", a.name, t(a.status === "me" ? "restore.account.me" : "restore.account.kept"))),
    created.length > 0 && person("plus", list(created.map((a) => a.name)), tn("restore.account.created", created.length)),
  ];
}

export async function restoreView({ toast }) {
  const box = h("div", { class: "stack stack--lg" });
  let upload = null; // { token, preview, file }
  // Chaque étape s'ouvre en haut de la page, titre visible.
  const show = (...children) => {
    replaceChildren(box, ...children);
    window.scrollTo(0, 0);
  };

  async function start(message) {
    if (upload) {
      discardRestoreUpload(upload.token).catch(() => {});
      upload = null;
    }
    const { backups } = await getRestore();
    const input = h("input", { type: "file", accept: ".zip,application/zip", class: "visually-hidden", tabindex: "-1", "aria-hidden": "true" });
    const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
    const progress = h("progress", { class: "restore-progress", max: "100", value: "0", hidden: true, "aria-label": t("restore.sending") });
    const choose = h("button", { type: "button", class: "btn btn--primary btn--block", onClick: () => input.click() }, icon("export"), t("restore.choose"));
    input.addEventListener("change", async () => {
      const file = input.files?.[0];
      input.value = "";
      if (!file) return;
      replaceChildren(status);
      choose.disabled = true;
      replaceChildren(choose, t("restore.sending"));
      progress.hidden = false;
      try {
        const result = await uploadRestore(file, (ratio) => {
          progress.value = String(Math.round(ratio * 100));
        });
        upload = { ...result, file };
        preview();
      } catch (error) {
        replaceChildren(status, errorText(error));
        status.focus();
        choose.disabled = false;
        replaceChildren(choose, icon("export"), t("restore.choose"));
        progress.hidden = true;
      }
    });
    show(
      message,
      h("p", { class: "muted" }, t("restore.intro")),
      status,
      input,
      choose,
      progress,
      backups.length > 0 &&
        h(
          "section",
          { class: "stack stack--sm", "aria-labelledby": "restore-backups" },
          h("h2", { class: "section-title", id: "restore-backups" }, t("restore.backups")),
          h("div", { class: "group" }, backups.map((backup) => backupRow(backup))),
          h("p", { class: "muted small" }, t("restore.backups.help")),
        ),
    );
  }

  function backupRow(backup) {
    return h(
      "button",
      {
        type: "button",
        class: "row row--link row--button",
        onClick: async () => {
          const ok = await confirmAction({
            title: t("restore.revert.title"),
            text: t("restore.revert.text", { date: moment(backup.created_at) }),
            confirm: t("restore.revert"),
            danger: true,
          });
          if (!ok) return;
          try {
            await revertRestore(backup.name);
            refreshOfflineData().catch(() => {});
            toast(t("restore.reverted"));
            await start(null);
          } catch (error) {
            toast(errorText(error));
          }
        },
      },
      h("span", { class: "module-icon module-icon--on" }, icon("history")),
      h(
        "span",
        { class: "row__main row__main--col" },
        h("span", { class: "row__title" }, t("restore.backup.title", { date: moment(backup.created_at) })),
        h("span", { class: "muted small" }, t("restore.backup.hint", { date: day(backup.expires_on, { day: "numeric", month: "long" }), size: megabytes(backup.size) })),
      ),
      icon("chev-r", "muted"),
    );
  }

  function preview() {
    const { preview: data, file } = upload;
    const sub = data.exported_at
      ? t("restore.file.sub", { size: megabytes(data.size), date: day(data.exported_at), name: data.exported_by ?? "?" })
      : megabytes(data.size);
    show(
      fileCard(file, sub, h("button", { type: "button", class: "btn btn--ghost btn--fit", onClick: () => start(null) }, t("restore.change"))),
      h("section", { class: "card stack stack--sm", "aria-labelledby": "restore-content" }, h("h2", { class: "card-title", id: "restore-content" }, t("restore.content")), figures(data.counts)),
      h("section", { class: "card stack stack--sm", "aria-labelledby": "restore-accounts" }, h("h2", { class: "card-title", id: "restore-accounts" }, t("restore.accounts")), accountRows(data.accounts)),
      h(
        "div",
        { class: "notice notice--warn" },
        icon("info"),
        h("span", { class: "stack stack--xs" }, h("strong", {}, t("restore.missing.title")), h("span", {}, t("restore.missing.text"))),
      ),
      h("button", { type: "button", class: "btn btn--primary btn--block", onClick: confirmStep }, t("restore.continue")),
    );
  }

  function confirmStep() {
    const { preview: data, file, token } = upload;
    const keep = h("input", { type: "checkbox", id: "restore-keep", checked: true });
    const understood = h("input", { type: "checkbox", id: "restore-understood" });
    const status = h("div", { class: "form-errors", role: "alert", tabindex: "-1" });
    const go = h("button", { type: "button", class: "btn btn--danger btn--lg btn--block", disabled: true }, t("restore.run"));
    understood.addEventListener("change", () => {
      go.disabled = !understood.checked;
    });
    go.addEventListener("click", async () => {
      go.disabled = true;
      replaceChildren(go, t("restore.running"));
      replaceChildren(status);
      try {
        const result = await restoreArchive(token, keep.checked);
        upload = null;
        refreshOfflineData().catch(() => {});
        done(result);
      } catch (error) {
        replaceChildren(status, errorText(error));
        status.focus();
        replaceChildren(go, t("restore.run"));
        go.disabled = !understood.checked;
      }
    });
    const now = data.current;
    show(
      fileCard(file, contentText({ recipes: data.counts.recipes, bottles: data.counts.bottles, products: data.counts.products })),
      h(
        "div",
        { class: "notice notice--danger", role: "note" },
        icon("info"),
        h(
          "span",
          { class: "stack stack--xs" },
          h("strong", {}, t("restore.replace.title")),
          h("span", {}, t("restore.replace.text", { recipes: tn("restore.count.recipes", now.recipes, { n: now.recipes }), bottles: tn("restore.count.bottles", now.bottles, { n: now.bottles }) })),
        ),
      ),
      h(
        "div",
        { class: "card stack stack--sm" },
        h("label", { class: "check check--top", for: "restore-keep" }, keep, h("span", { class: "row__main row__main--col" }, h("span", {}, t("restore.keep")), h("span", { class: "muted small" }, t("restore.keep.hint")))),
        h("label", { class: "check check--top", for: "restore-understood" }, understood, h("span", {}, t("restore.understood"))),
      ),
      status,
      go,
      h("button", { type: "button", class: "btn btn--ghost btn--block", onClick: () => start(null) }, t("common.cancel")),
      h("p", { class: "muted small" }, t("restore.busy")),
    );
  }

  function done(result) {
    const created = result.created ?? [];
    const names = list(created.map((a) => a.name));
    show(
      h(
        "div",
        { class: "restore-done stack stack--sm", role: "status" },
        h("span", { class: "restore-done__mark", "aria-hidden": "true" }, icon("check")),
        h("h2", { class: "title" }, t("restore.done")),
        h("p", { class: "muted" }, `${contentText(result.counts)}.`),
      ),
      (created.length > 0 || result.backup) &&
        h(
          "div",
          { class: "group" },
          created.length > 0 &&
            h(
              "a",
              { class: "row row--link", href: "#/reglages/comptes" },
              h("span", { class: "module-icon module-icon--on" }, icon("users")),
              h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, tn("restore.done.accounts", created.length, { n: created.length })), h("span", { class: "muted small" }, tn("restore.done.accounts.hint", created.length, { names }))),
              icon("chev-r", "muted"),
            ),
          result.backup &&
            h(
              "a",
              { class: "row row--link", href: RESTORE_PAGE, onClick: (event) => { event.preventDefault(); start(null); } },
              h("span", { class: "module-icon module-icon--on" }, icon("history")),
              h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, t("restore.done.backup")), h("span", { class: "muted small" }, t("restore.done.backup.hint", { date: day(result.backup.expires_on, { day: "numeric", month: "long" }) }))),
              icon("chev-r", "muted"),
            ),
        ),
      // Rechargement complet : réglages, modules et accueil viennent peut-être de l'archive.
      h("button", { type: "button", class: "btn btn--primary btn--lg btn--block", onClick: () => { location.hash = "#/"; location.reload(); } }, t("restore.home")),
    );
  }

  await start(null);
  return [head(t("restore.title"), ADMIN_SETTINGS), box];
}
