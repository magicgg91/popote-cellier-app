// Réglages › Hors ligne : ce que ce téléphone garde, mise à jour des données,
// modifications en attente du réseau (chacune annulable) et celles qui n'ont pas pu partir.
import { levelText } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { getLocale, t, tn } from "../i18n.js";
import {
  cancelPending, clearConflicts, conflicts, OFFLINE_PARTS, offlineSettings, offlineStatus, onOfflineChange, pending, refreshOfflineData,
  saveOfflineSettings, sync,
} from "../offline.js";
import { linkRow, section, settingsHead } from "./settings.js";
import { quantityText } from "../stock-text.js";

const PART_ICONS = { cellar: "bottle", stock: "basket", recipes: "book" };
const PART_MODULES = { cellar: "cellar", stock: "stock", recipes: "recipes" };

function when(iso, withDay = false) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const options = withDay ? { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" } : { hour: "numeric", minute: "2-digit" };
  return new Intl.DateTimeFormat(getLocale(), options).format(date);
}

const sameDay = (iso) => new Date(iso).toDateString() === new Date().toDateString();

function switchRow(id, iconName, title, hint, on, onToggle) {
  return h("div", { class: "row" },
    h("span", { class: `module-icon${on ? " module-icon--on" : ""}` }, icon(iconName)),
    h("span", { class: "row__main row__main--col" },
      h("span", { class: "row__title", id }, title),
      hint && h("span", { class: "muted small" }, hint)),
    h("button", { type: "button", role: "switch", class: "switch", "aria-checked": String(on), "aria-labelledby": id, "data-focus-key": id, onClick: onToggle }));
}

export function offlineSettingsView({ profile, toast, onLeave }) {
  const box = h("div", { class: "stack stack--lg" });
  const enabled = new Set(profile.modules.filter((module) => module.enabled).map((module) => module.id));
  const parts = OFFLINE_PARTS.filter((part) => enabled.has(PART_MODULES[part]));
  let updating = false;

  async function update() {
    updating = true;
    draw();
    const result = await refreshOfflineData();
    updating = false;
    toast(t(result ? "offline.update.done" : navigator.serviceWorker?.controller ? "error.server" : "offline.update.unsupported"));
    draw();
  }

  function partHint(part, settings) {
    const counts = settings.updated?.parts?.includes(part) ? settings.updated.counts ?? {} : {};
    const n = counts[part];
    return n == null ? t(`offline.part.${part}.hint`) : `${t(`offline.part.${part}.hint`)} · ${tn(`offline.part.${part}.count`, n, { n })}`;
  }

  function keepSection(settings) {
    const rows = parts.map((part) => switchRow(`offline-${part}`, PART_ICONS[part], t(`offline.part.${part}`), partHint(part, settings), settings.parts[part], () => {
      const on = !settings.parts[part];
      saveOfflineSettings({ parts: { ...settings.parts, [part]: on } });
      if (on) update();
      else draw();
    }));
    const photosHint = settings.photos && settings.updated?.photos ? `${t("offline.photos.hint")} · ${tn("offline.photos.count", settings.updated.photos, { n: settings.updated.photos })}` : t("offline.photos.hint");
    rows.push(switchRow("offline-photos", "image", t("offline.photos"), photosHint, settings.photos, () => {
      saveOfflineSettings({ photos: !settings.photos });
      if (!settings.photos) update();
      else draw();
    }));
    const updated = settings.updated?.generated_at;
    const last = updated ? t("offline.updated", { date: sameDay(updated) ? t("offline.today", { time: when(updated) }) : when(updated, true) }) : t("offline.updated.never");
    return section(
      "offline-keep",
      t("offline.keep"),
      h("div", { class: "group" }, rows),
      h("p", { class: "muted small section-help" }, `${t("offline.keep.help")} ${last}`),
      h("div", {}, h("button", {
        type: "button", class: "btn btn--secondary", disabled: updating || !navigator.onLine, "data-focus-key": "offline-update", onClick: update,
      }, icon("refresh"), t(updating ? "offline.update.running" : "offline.update"))),
    );
  }

  function changesSection() {
    const status = offlineStatus();
    const hint = status.pending ? tn("offline.pending.count", status.pending, { n: status.pending }) : t("offline.pending.none");
    return section("offline-changes", t("offline.changes"),
      h("div", { class: "group" }, linkRow("#/reglages/hors-ligne/attente", "history", t("offline.pending.row"), hint,
        status.conflicts ? h("span", { class: "badge" }, String(status.conflicts)) : null)));
  }

  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    const settings = offlineSettings();
    replaceChildren(box, keepSection(settings), changesSection());
    if (focused) box.querySelector(`[data-focus-key="${focused}"]`)?.focus();
  }
  draw();
  onLeave(onOfflineChange(() => !updating && draw()));
  return [settingsHead(t("offline.title")), box];
}

// --- Modifications en attente

function opText(op) {
  if (op.kind === "out") return t(`offline.op.out.${op.body.status}`);
  if (op.kind === "add") return tn("offline.op.add", op.body.bottles.length - (op.removed?.length ?? 0), { n: op.body.bottles.length - (op.removed?.length ?? 0) });
  if (op.kind === "level") return t("offline.op.level", { level: op.body.level ? levelText(op.body.level) : "—" });
  return t("offline.op.lot", { from: quantityText(op.old_quantity, op.unit), to: quantityText(op.body.quantity, op.unit) });
}

function conflictText(op) {
  const reasons = { status_invalid: "changed", slot_taken: "changed", not_found: "gone", forbidden: "forbidden", read_only: "forbidden" };
  return t(`offline.conflict.${reasons[op.code] ?? (op.status === 404 ? "gone" : op.status === 403 ? "forbidden" : "refused")}`);
}

export function offlinePendingView({ toast, onLeave }) {
  const box = h("div", { class: "stack stack--lg" });
  let sending = false;

  function conflictsNotice() {
    const failed = conflicts();
    if (!failed.length) return null;
    return h("div", { class: "notice notice--warn offline-conflicts", role: "status" },
      h("p", { class: "row__title" }, tn("offline.conflicts.title", failed.length, { n: failed.length })),
      h("ul", { class: "stack stack--sm" }, failed.map((op) => h("li", {}, t("offline.conflict.line", { name: op.name, change: opText(op), reason: conflictText(op) })))),
      h("p", {}, t("offline.conflicts.nothing")),
      h("div", {}, h("button", { type: "button", class: "btn btn--ghost", onClick: clearConflicts }, t("offline.conflicts.ok"))));
  }

  function list() {
    const ops = pending();
    if (!ops.length) return h("p", { class: "muted" }, t("offline.pending.empty"));
    return h("div", { class: "group" }, ops.map((op) => h("div", { class: "row" },
      h("span", { class: "module-icon module-icon--on" }, icon(op.kind === "lot" ? "basket" : "bottle")),
      h("span", { class: "row__main row__main--col" },
        h("span", { class: "row__title" }, op.name),
        h("span", { class: "muted small" }, `${opText(op)} · ${when(op.created_at, !sameDay(op.created_at))}`)),
      h("button", {
        type: "button", class: "btn btn--ghost", "aria-label": t("offline.pending.cancel.label", { name: op.name }),
        onClick: () => {
          cancelPending(op.id);
          toast(t("offline.pending.cancelled"));
        },
      }, t("common.cancel")))));
  }

  function draw() {
    const status = offlineStatus();
    replaceChildren(
      box,
      conflictsNotice(),
      h("p", { class: "muted" }, t("offline.pending.intro")),
      list(),
      status.pending > 0 && status.online && h("div", {}, h("button", {
        type: "button", class: "btn btn--secondary", disabled: sending,
        onClick: async () => {
          sending = true;
          draw();
          const result = await sync();
          sending = false;
          if (!result.sent && !result.failed) toast(t("offline.send.later"));
          draw();
        },
      }, icon("send"), t("offline.send"))),
      h("p", { class: "muted small section-help" }, t("offline.allowed")),
    );
  }
  draw();
  onLeave(onOfflineChange(() => !sending && draw()));
  return [settingsHead(t("offline.pending.title"), "#/reglages/hors-ligne"), box];
}
