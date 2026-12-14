// Notifications : la liste (cloche de l'accueil) et Réglages › Notifications.
// Chaque notification vient d'un module (Stock, Cave) ou de Listo ; elle disparaît
// d'elle-même quand sa raison disparaît (produit racheté, bouteille bue…).
import { getNotifications, getNotificationSettings, readNotifications, saveNotificationSettings, testPush } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { selectBox } from "../components.js";
import { getLocale, t, tn } from "../i18n.js";
import { listoAvailable, listoButton } from "../listo.js";
import { currentSubscription, disablePush, enablePush, pushSupport } from "../push.js";
import { formatDay, todayIso } from "../recipe-ui.js";
import { quantityText } from "../stock-text.js";
import { section, settingsHead } from "./settings.js";

const KIND_ICONS = { stock_low: "basket", use_by: "clock", cellar_drink: "wine", cellar_opened: "bottle", listo_waiting: "send", meal_news: "users", meal_reminder: "calendar" };
const DAY_MS = 24 * 3600 * 1000;

const isoDay = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
const daysBetween = (from, to) => Math.round((new Date(`${to}T12:00:00`) - new Date(`${from}T12:00:00`)) / DAY_MS);

// Même phrase que le résumé du téléphone (app/notifications.py, fonction text).
function notificationText(item, today = todayIso()) {
  const { kind, params } = item;
  const name = params.name ?? "";
  if (kind === "stock_low") return t("notif.stock_low", { name });
  if (kind === "use_by") {
    const days = daysBetween(today, params.date);
    const state = days < 0 ? "past" : days === 0 ? "today" : days === 1 ? "tomorrow" : "soon";
    return t(`notif.use_by.${state}`, { name, days });
  }
  // Bière : sa date limite, dite comme celle d'un produit du stock.
  if (kind === "cellar_drink" && params.date) {
    const days = daysBetween(today, params.date);
    return t(`notif.beer.${days < 0 ? "past" : days === 0 ? "today" : days === 1 ? "tomorrow" : "soon"}`, { name, days });
  }
  if (kind === "cellar_drink") return t(`notif.cellar.${params.window}`, { name, year: params.until ?? "" });
  if (kind === "cellar_opened") {
    const days = Math.max(0, daysBetween(params.opened_on, today));
    return tn("notif.cellar.opened", days, { name, days });
  }
  if (kind === "listo_waiting") return tn("notif.listo", params.count, { count: params.count });
  if (kind === "meal_news") {
    const parts = [
      params.responses ? tn("notif.meal.responses", params.responses, { n: params.responses }) : "",
      params.contributions ? tn("notif.meal.contributions", params.contributions, { n: params.contributions }) : "",
    ];
    const what = parts[0] && parts[1] ? t("notif.meal.both", { first: parts[0], second: parts[1] }) : parts[0] || parts[1];
    return t("notif.meal.news", { what, name });
  }
  if (kind === "meal_reminder") return t("notif.meal.reminder", { name });
  return kind;
}

function detailText({ kind, params }) {
  if (kind === "stock_low") return t("notif.detail.stock_low", { quantity: quantityText(params.quantity, params.unit), threshold: quantityText(params.threshold, params.unit) });
  if (kind === "use_by") return t("notif.detail.use_by", { date: formatDay(params.date, { day: "numeric", month: "long" }) });
  if (kind === "cellar_opened") return t("notif.detail.cellar_opened", { date: formatDay(params.opened_on, { day: "numeric", month: "long", year: "numeric" }) });
  if (kind === "listo_waiting") return t("notif.detail.listo");
  return "";
}

const timeFormats = new Map();
function timeText(iso, now) {
  const moment = new Date(iso);
  const format = (options) => {
    const key = `${getLocale()}|${JSON.stringify(options)}`;
    if (!timeFormats.has(key)) timeFormats.set(key, new Intl.DateTimeFormat(getLocale(), options));
    return timeFormats.get(key).format(moment);
  };
  const age = daysBetween(isoDay(moment), isoDay(now));
  if (age === 0) return format({ hour: "numeric", minute: "2-digit" });
  if (age < 7) return format({ weekday: "long" });
  return format({ day: "numeric", month: "short" });
}

function groupOf(iso, now) {
  const age = daysBetween(isoDay(new Date(iso)), isoDay(now));
  return age === 0 ? "today" : age < 7 ? "week" : "older";
}

export async function notificationsView({ profile, toast }) {
  let data = await getNotifications();
  const box = h("div", { class: "stack" });
  const readAll = h("button", {
    type: "button", class: "link-button link-button--small",
    onClick: async () => {
      try {
        await readNotifications();
        data.items.forEach((item) => (item.read = true));
        data.unread = 0;
        draw();
      } catch {
        toast(t("error.save"));
      }
    },
  }, t("notif.read_all"));
  const unreadText = h("span", { class: "muted small spacer" });
  const toolbar = h("div", { class: "notif-toolbar" }, unreadText, readAll);
  const enabled = (id) => profile.modules.some((module) => module.id === id && module.enabled);

  const markRead = (item) => {
    if (item.read) return;
    item.read = true;
    data.unread = Math.max(0, data.unread - 1);
    readNotifications([item.id]).catch(() => {});
  };

  // Où mène la notification quand on la touche.
  function target({ kind, params }) {
    if (kind === "stock_low" || kind === "use_by") return `#/stock/${params.product_id}`;
    if (kind === "cellar_drink" || kind === "cellar_opened") return `#/cave/${params.item_id}`;
    if (kind === "listo_waiting") return "#/reglages/connexions?listo";
    if (kind === "meal_news" || kind === "meal_reminder") return `#/repas/${params.meal_id}`;
    return null;
  }

  // Gestes de plus : envoyer à Listo, chercher des recettes.
  function actions(item) {
    const { kind, params } = item;
    const list = [];
    if (kind === "stock_low" && listoAvailable(profile)) {
      const send = listoButton(() => [{ name: params.name, quantity: "" }], { profile, toast }, "btn--secondary btn--compact");
      send.classList.remove("btn--block");
      send.addEventListener("click", () => markRead(item));
      list.push(send);
    }
    if (kind === "use_by" && enabled("recipes")) {
      list.push(h("a", { class: "btn btn--secondary btn--compact", href: `#/recettes?q=${encodeURIComponent(params.name)}`, onClick: () => markRead(item) }, t("notif.action.recipes")));
    }
    return list.length ? h("div", { class: "notif__actions" }, list) : null;
  }

  function entry(item, now) {
    const detail = detailText(item);
    const meta = [item.params.household, timeText(item.created_at, now)].filter(Boolean).join(" · ");
    const href = target(item);
    const content = [
      h("span", { class: "notif__title" }, !item.read && h("span", { class: "visually-hidden" }, `${t("notif.unread")} : `), notificationText(item)),
      detail && h("span", { class: "small" }, detail),
      h("span", { class: "muted small" }, meta),
    ];
    return h(
      "li",
      { class: `notif${item.read ? "" : " notif--unread"}` },
      h("span", { class: "module-icon module-icon--on" }, icon(KIND_ICONS[item.kind] ?? "info")),
      h("div", { class: "notif__main" },
        href ? h("a", { class: "notif__link", href, onClick: () => markRead(item) }, content) : h("div", { class: "notif__link" }, content),
        actions(item)),
      !item.read && h("span", { class: "notif__dot", "aria-hidden": "true" }),
    );
  }

  function draw() {
    const now = new Date();
    toolbar.hidden = !data.unread;
    unreadText.textContent = tn("notif.unread.count", data.unread, { n: data.unread });
    if (!data.items.length) {
      replaceChildren(box, h("div", { class: "card empty" }, icon("bell", "icon--lg"), h("p", {}, t("notif.empty"))));
      return;
    }
    const groups = ["today", "week", "older"].map((group) => [group, data.items.filter((item) => groupOf(item.created_at, now) === group)]).filter(([, items]) => items.length);
    replaceChildren(
      box,
      ...groups.map(([group, items]) => section(`notif-${group}`, t(`notif.group.${group}`), h("ul", { class: "group notif-list", role: "list" }, items.map((item) => entry(item, now))))),
    );
  }
  draw();
  return [
    h(
      "header",
      { class: "page-head page-head--tight" },
      h("a", { class: "icon-btn icon-btn--flat", href: "#/", "aria-label": t("common.back") }, icon("chev-l")),
      h("div", { class: "page-head__text" }, h("h1", { class: "title" }, t("notif.title"))),
      h("a", { class: "icon-btn icon-btn--flat", href: "#/reglages/notifications", "aria-label": t("notif.settings.title") }, icon("sliders")),
    ),
    toolbar,
    box,
  ];
}

// --- Réglages › Notifications

// « 8 h » en français, « 8:00 » en anglais (horloge sur 24 heures, comme le reste de l'appli).
const hourText = (hour) => t("notif.settings.hour.value", { hour });

const deviceZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "";

export async function notificationSettingsView({ toast }) {
  let settings = await getNotificationSettings();
  // Fuseau de l'appareil : le résumé part à l'heure choisie, là où l'on est.
  const zone = deviceZone();
  if (zone && zone !== settings.timezone) {
    settings = await saveNotificationSettings({ timezone: zone }).catch(() => settings);
  }
  let subscribed = Boolean(await currentSubscription().catch(() => null));
  const box = h("div", { class: "stack stack--lg" });

  async function save(changes) {
    try {
      settings = await saveNotificationSettings(changes);
    } catch {
      toast(t("error.save"));
    }
    draw();
  }

  async function togglePush() {
    try {
      if (subscribed) {
        settings = { ...settings, ...(await disablePush()) };
        subscribed = false;
      } else {
        settings = { ...settings, ...(await enablePush(settings.push_key)) };
        subscribed = true;
        if (zone) settings = await saveNotificationSettings({ timezone: zone });
      }
    } catch (error) {
      toast(t(error?.message === "denied" ? "notif.settings.push.refused" : "error.save"));
    }
    draw();
  }

  function deviceSection() {
    const support = pushSupport();
    const rows = [
      h("div", { class: "row" },
        h("span", { class: "module-icon module-icon--on" }, icon("phone")),
        h("span", { class: "row__main row__main--col" },
          h("span", { class: "row__title", id: "notif-push" }, t("notif.settings.push")),
          h("span", { class: "muted small" }, t("notif.settings.push.hint"))),
        support === "ok" || subscribed
          ? h("button", { type: "button", role: "switch", class: "switch", "aria-checked": String(subscribed), "aria-labelledby": "notif-push", "data-focus-key": "notif-push", onClick: togglePush })
          : null),
    ];
    if (subscribed) {
      const select = h("select", { class: "field field--small notif-hour", id: "notif-hour", onChange: () => save({ digest_hour: Number(select.value) }) },
        Array.from({ length: 24 }, (_, hour) => h("option", { value: String(hour), selected: hour === settings.digest_hour }, hourText(hour))));
      rows.push(h("div", { class: "row" },
        h("span", { class: "module-icon" }, icon("clock")),
        h("label", { class: "row__main row__title", for: "notif-hour" }, t("notif.settings.hour")),
        selectBox(select)));
    }
    const help = support === "ok" || subscribed ? t("notif.settings.push.help") : t(`notif.settings.push.${support}`);
    return section(
      "notif-device",
      t("notif.settings.device"),
      h("div", { class: "group" }, rows),
      h("p", { class: "muted small section-help" }, help),
      subscribed && h("div", {}, h("button", {
        type: "button", class: "btn btn--secondary",
        onClick: async (event) => {
          event.currentTarget.disabled = true;
          try {
            const result = await testPush();
            toast(tn("notif.settings.test.done", result.reached, { n: result.reached }));
          } catch {
            toast(t("error.server"));
          } finally {
            event.target.closest("button").disabled = false;
          }
        },
      }, icon("send"), t("notif.settings.test"))),
    );
  }

  function kindsSection() {
    const kinds = Object.keys(settings.kinds).filter((kind) => settings.available[kind]);
    if (!kinds.length) return section("notif-kinds", t("notif.settings.kinds"), h("p", { class: "muted small section-help" }, t("notif.settings.kinds.none")));
    return section(
      "notif-kinds",
      t("notif.settings.kinds"),
      h("div", { class: "group" }, kinds.map((kind) => h("div", { class: "row" },
        h("span", { class: "module-icon module-icon--on" }, icon(KIND_ICONS[kind])),
        h("span", { class: "row__main row__main--col" },
          h("span", { class: "row__title", id: `notif-kind-${kind}` }, t(`notif.kind.${kind}`)),
          h("span", { class: "muted small" }, t(`notif.kind.${kind}.hint`, { days: settings.use_by_days }))),
        h("button", {
          type: "button", role: "switch", class: "switch", "aria-checked": String(settings.kinds[kind]), "aria-labelledby": `notif-kind-${kind}`,
          "data-focus-key": `notif-kind-${kind}`,
          onClick: () => save({ kinds: { [kind]: !settings.kinds[kind] } }),
        })))),
    );
  }

  function draw() {
    const focused = document.activeElement?.dataset?.focusKey;
    replaceChildren(box, deviceSection(), kindsSection());
    if (focused) box.querySelector(`[data-focus-key="${focused}"]`)?.focus();
  }
  draw();
  return [settingsHead(t("notif.settings.title")), box];
}
