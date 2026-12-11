// « Envoyer à Listo » : feuille de confirmation où l'on choisit quoi envoyer, avec quelle
// quantité et dans quelle liste (une liste par produit). Rien ne part sans « Envoyer ».
// Noms de listes, rayons et messages viennent de Listo : affichés en texte, jamais en HTML.
import { ApiError, listoCancel, listoEnqueue, listoLists, listoSend } from "./api.js";
import { h, icon, replaceChildren } from "./dom.js";
import { selectBox } from "./components.js";
import { t, tn } from "./i18n.js";
import { sheet } from "./recipe-ui.js";

const MAX_QUANTITY = 30;
const MAX_NAME = 100;

// Le bouton n'apparaît que pour un compte qui a donné l'adresse de son Listo.
export const listoAvailable = (profile) => Boolean(profile?.listo && profile.listo.status !== "off");

export function listoErrorText(code, message) {
  if (code === "refused" && message) return t("listo.error.refused", { message });
  const key = `listo.error.${code}`;
  return code && t(key) !== key ? t(key) : t("error.server");
}

// Listo ne répond pas : l'envoi peut être gardé et repartir tout seul (7 jours au plus).
const WAIT_CODES = ["unreachable", "busy"];

const errorOf = (error) => (error instanceof ApiError && error.detail && typeof error.detail === "object" ? error.detail : {});

// Bouton « Envoyer à Listo ». items() : [{ name, quantity }] au moment de l'appui.
export function listoButton(items, { profile, toast }, extraClass = "btn--primary") {
  return h("button", {
    type: "button",
    class: `btn btn--block ${extraClass}`,
    onClick: () => {
      // Pas encore connecté, ou connexion coupée : les réglages expliquent quoi faire.
      if (profile.listo.status === "connected") {
        openSendSheet(items(), toast);
        return;
      }
      for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
      location.hash = "#/reglages/connexions?listo";
    },
  }, icon("send"), t("listo.send"));
}

function settingsLink(dialog) {
  return h("a", { class: "btn btn--secondary btn--block", href: "#/reglages/connexions?listo", onClick: () => dialog.close() }, t("listo.settings.open"));
}

async function openSendSheet(items, toast) {
  const body = h("div", { class: "stack" }, h("p", { class: "muted", role: "status" }, t("listo.loading")));
  const dialog = sheet(t("listo.send.title"), body);
  let data;
  try {
    data = await listoLists(items.map((item) => item.name));
  } catch (error) {
    const { code, message } = errorOf(error);
    if (WAIT_CODES.includes(code)) {
      offerToWait(items, body, dialog, toast);
      return;
    }
    replaceChildren(body, h("p", { class: "notice notice--warn", role: "alert" }, listoErrorText(code, message)),
      ["lost", "not_connected", "reconnect", "read_only"].includes(code) && settingsLink(dialog));
    return;
  }
  if (!data.lists.length) {
    replaceChildren(body, h("p", { class: "notice notice--warn", role: "alert" }, t("listo.no_lists")), settingsLink(dialog));
    return;
  }
  const names = new Map(data.lists.map((list) => [list.id, list.name]));
  const rows = items.map((item) => ({
    // source : le nom d'origine (recette, stock), pour retenir la liste même si le nom est changé.
    source: item.name,
    // Nom changé la dernière fois (« Oignons » pour « Oignon émincé ») : proposé d'office.
    name: (data.names?.[item.name] ?? item.name).slice(0, MAX_NAME),
    quantity: (item.quantity ?? "").slice(0, MAX_QUANTITY),
    checked: true,
    list: data.choices[item.name] ?? data.lists[0].id,
  }));
  const several = data.lists.length > 1;
  const listSelect = (value, label, disabled, onChange) =>
    selectBox(h("select", { class: "field listo-row__list", "aria-label": label, disabled, onChange: (event) => onChange(event.target.value) },
      data.lists.map((list) => h("option", { value: list.id, selected: list.id === value }, list.name))));

  const list = h("div", { class: "group" });
  const send = h("button", { type: "button", class: "btn btn--primary btn--lg btn--block", onClick: () => submit() });
  const problem = h("div");
  function drawButton() {
    const chosen = rows.filter((row) => row.checked);
    const n = chosen.length;
    send.disabled = n === 0 || chosen.some((row) => !row.name.trim());
    replaceChildren(send, icon("send"), tn("listo.send.count", n, { n }));
  }
  function drawRows() {
    replaceChildren(list, rows.map((row) => {
      const box = h("button", {
        type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(row.checked), "aria-label": t("listo.pick", { name: row.source }),
        onClick: () => {
          row.checked = !row.checked;
          drawRows();
        },
      }, icon("check", "icon--sm"));
      // Nom modifiable : « Oignon émincé » dans la recette, « Oignons » dans la liste de courses.
      const name = h("input", {
        class: "field listo-row__name", value: row.name, maxlength: String(MAX_NAME), autocomplete: "off",
        "aria-label": t("listo.name", { name: row.source }), disabled: !row.checked, "aria-invalid": row.name.trim() ? null : "true",
      });
      name.addEventListener("input", () => {
        row.name = name.value;
        if (row.name.trim()) name.removeAttribute("aria-invalid");
        else name.setAttribute("aria-invalid", "true");
        drawButton();
      });
      const quantity = h("input", {
        class: "field listo-row__quantity", value: row.quantity, maxlength: String(MAX_QUANTITY), autocomplete: "off",
        placeholder: t("listo.quantity.placeholder"), "aria-label": t("listo.quantity", { name: row.source }), disabled: !row.checked,
      });
      quantity.addEventListener("input", () => (row.quantity = quantity.value));
      return h("div", { class: `pick-row listo-row${row.checked ? "" : " pick-row--off"}` }, box,
        h("div", { class: `listo-row__fields${several ? "" : " listo-row__fields--one"}` }, name, quantity,
          several && listSelect(row.list, t("listo.list.of", { name: row.source }), !row.checked, (value) => (row.list = value))));
    }));
    drawButton();
  }

  // Plusieurs listes : un choix pour tout envoyer au même endroit, puis produit par produit.
  const all = several && h("label", { class: "listo-all" }, h("span", { class: "muted small" }, t("listo.list.all")),
    selectBox(h("select", { class: "field", onChange: (event) => {
      if (!event.target.value) return;
      for (const row of rows) row.list = event.target.value;
      event.target.value = "";
      drawRows();
    } }, h("option", { value: "" }, t("listo.list.choose")), data.lists.map((l) => h("option", { value: l.id }, l.name)))));

  async function submit() {
    const chosen = rows.filter((row) => row.checked);
    send.disabled = true;
    replaceChildren(problem);
    let result;
    try {
      result = await listoSend(chosen.map((row) => ({ name: row.name.trim(), quantity: row.quantity.trim(), list_id: row.list, key: row.source })), true);
    } catch (error) {
      const { code, message } = errorOf(error);
      replaceChildren(problem, h("p", { class: "notice notice--warn", role: "alert" }, listoErrorText(code, message)),
        ["lost", "not_connected", "reconnect", "read_only"].includes(code) && settingsLink(dialog));
      drawButton();
      return;
    }
    if (result.queued && !result.results.length) {
      showKept(body, dialog, toast, result.queued, chosen.map((row) => ({ name: row.name.trim(), quantity: row.quantity.trim(), list: names.get(row.list) ?? "" })));
      return;
    }
    showResults(chosen, result.results, result.queued);
  }

  function resultText(row, result) {
    const listName = names.get(row.list) ?? "";
    switch (result.status) {
      case "created": {
        const place = result.aisle || result.store;
        return place ? t("listo.result.created.place", { list: listName, place }) : t("listo.result.created", { list: listName });
      }
      case "reused":
        return result.quantity ? t("listo.result.reused.quantity", { list: listName, quantity: result.quantity }) : t("listo.result.reused", { list: listName });
      case "already":
        return t("listo.result.already", { list: listName });
      case "refused":
        return t("listo.error.refused", { message: result.message || "" });
      case "error":
        return WAIT_CODES.includes(result.code) ? t("listo.result.waiting") : listoErrorText(result.code, result.message);
      default:
        return listoErrorText(result.code, result.message);
    }
  }

  function showResults(chosen, results, queued) {
    const done = results.filter((result) => result.status !== "error" && result.status !== "refused").length;
    replaceChildren(body,
      h("p", { role: "status" }, t(done === results.length ? "listo.done" : "listo.done.partial", { n: done, total: results.length })),
      queued && h("p", { class: "notice notice--warn" }, icon("clock"), h("span", {}, tn("listo.wait.kept.partial", queued.count, { n: queued.count }))),
      h("div", { class: "group" }, results.map((result, index) => {
        const ok = result.status !== "error" && result.status !== "refused";
        return h("div", { class: "row" },
          icon(ok ? "check" : "close", ok ? "accent-text" : "warn-text"),
          h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, result.name || chosen[index].name),
            h("span", { class: ok ? "muted small" : "small warn-text" }, resultText(chosen[index], result))));
      })),
      h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => dialog.close() }, t("common.close")));
    if (done) toast(tn("listo.sent", done, { n: done }));
  }

  drawRows();
  replaceChildren(body,
    !several && h("p", { class: "muted small" }, t("listo.send.help.one", { list: data.lists[0].name })),
    all, list, problem, send);
}

// Produits gardés (lecture seule) : nom, puis quantité et liste.
function keptRows(rows) {
  return h("div", { class: "group" }, rows.map((row) => h("div", { class: "row" },
    h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, row.name),
      h("span", { class: "muted small" }, [row.quantity, row.list || t("listo.wait.usual.short")].filter(Boolean).join(" · "))))));
}

// L'envoi est gardé : « Fermer », ou « Annuler l'envoi » tant qu'il n'est pas parti.
function showKept(body, dialog, toast, entry, rows) {
  const cancel = h("button", {
    type: "button", class: "btn btn--ghost btn--fit",
    onClick: async () => {
      cancel.disabled = true;
      try {
        await listoCancel(entry.id);
        toast(t("listo.wait.cancelled"));
        dialog.close();
      } catch {
        // Déjà parti entre-temps, ou plus là : rien à annuler.
        dialog.close();
      }
    },
  }, t("listo.wait.cancel"));
  replaceChildren(body,
    h("p", { class: "notice notice--warn", role: "status" }, icon("clock"), h("span", {}, t("listo.wait.kept"))),
    keptRows(rows),
    h("div", { class: "row-actions row-actions--wrap" },
      h("button", { type: "button", class: "btn btn--primary btn--fit", onClick: () => dialog.close() }, t("common.close")), cancel));
}

// Listo ne répond pas à l'ouverture : les listes sont inconnues, mais l'envoi peut attendre.
// Chaque produit ira dans sa liste habituelle, choisie au moment où l'envoi repart.
function offerToWait(items, body, dialog, toast) {
  const rows = items.map((item) => ({
    name: item.name.slice(0, MAX_NAME), quantity: (item.quantity ?? "").slice(0, MAX_QUANTITY), checked: true,
  }));
  const list = h("div", { class: "group" });
  const keep = h("button", { type: "button", class: "btn btn--primary btn--lg btn--block", onClick: () => submit() });
  const problem = h("div");
  function draw() {
    replaceChildren(list, rows.map((row) => h("div", { class: `pick-row${row.checked ? "" : " pick-row--off"}` },
      h("button", {
        type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(row.checked), "aria-label": t("listo.pick", { name: row.name }),
        onClick: () => {
          row.checked = !row.checked;
          draw();
        },
      }, icon("check", "icon--sm")),
      h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, row.name), row.quantity && h("span", { class: "muted small" }, row.quantity)))));
    const n = rows.filter((row) => row.checked).length;
    keep.disabled = n === 0;
    replaceChildren(keep, icon("clock"), tn("listo.wait.queue", n, { n }));
  }
  async function submit() {
    const chosen = rows.filter((row) => row.checked);
    keep.disabled = true;
    replaceChildren(problem);
    try {
      const entry = await listoEnqueue(chosen.map((row) => ({ name: row.name, quantity: row.quantity, key: row.name })));
      showKept(body, dialog, toast, entry, chosen.map((row) => ({ name: row.name, quantity: row.quantity, list: "" })));
    } catch (error) {
      const { code, message } = errorOf(error);
      replaceChildren(problem, h("p", { class: "notice notice--warn", role: "alert" }, listoErrorText(code, message)));
      draw();
    }
  }
  draw();
  replaceChildren(body,
    h("p", { class: "notice notice--warn", role: "status" }, icon("info"), h("span", {}, t("listo.wait.down"))),
    list, h("p", { class: "muted small" }, t("listo.wait.usual")), problem, keep);
}
