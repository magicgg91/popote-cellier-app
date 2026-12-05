// Mettre à jour un spiritueux depuis sa fiche de La Maison du Whisky : la fiche est relue,
// seuls les champs qui diffèrent sont proposés, et la personne coche ce qu'elle reprend.
// Une valeur saisie à la main n'est jamais remplacée d'office.
import { applyLmdwUpdate, checkLmdwUpdate } from "../api.js";
import { categoryText, cellarErrorText, number, styleText } from "../cellar-ui.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t } from "../i18n.js";
import { sheet } from "../recipe-ui.js";

const LONG = ["description", "nose", "palate", "finish"];

function label(item, field) {
  if (field === "producer") return t("cellar.field.producer.spirit");
  if (field === "region" && item.type === "rum") return t("cellar.field.zone");
  if (field === "category" && item.type === "gin") return t("cellar.field.style");
  if (field === "photo") return t("cellar.field.photo");
  return t(`cellar.field.${field}`);
}

function valueText(item, field, value) {
  if (value == null || value === "") return "";
  switch (field) {
    case "abv": return `${number(value)} %`;
    case "age": return t("cellar.age.value", { n: value });
    case "category": return categoryText({ type: item.type, details: { category: value } });
    case "bottler": return t(`cellar.bottler.${value}`);
    case "peat": return t(`cellar.peat.long.${value}`);
    case "style": return styleText(value);
    case "photo": return t("cellar.lmdw.update.photo");
    default: return Array.isArray(value) ? value.join(", ") : String(value);
  }
}

export function lmdwUpdateSheet({ item, onApplied }) {
  const body = h("div", { class: "stack", "aria-live": "polite" });
  const dialog = sheet(t("cellar.lmdw.update.title"), body);

  const fail = (error) => replaceChildren(body,
    h("p", { class: "notice notice--warn", role: "status" }, cellarErrorText(error)),
    h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: start }, t("common.retry")));

  async function start() {
    replaceChildren(body, h("p", { class: "loading muted", role: "status" }, t("cellar.lmdw.update.reading")));
    try {
      show(await checkLmdwUpdate(item.id));
    } catch (error) {
      fail(error);
    }
  }

  function show({ changes, same }) {
    const sameText = same.length > 0 && h("p", { class: "muted small" }, t("cellar.lmdw.update.same", { fields: same.map((field) => label(item, field).toLowerCase()).join(", ") }));
    if (!changes.length) {
      replaceChildren(body, h("p", { class: "notice notice--success", role: "status" }, icon("check"), h("span", {}, t("cellar.lmdw.update.none"))), sameText);
      return;
    }
    // Cochés d'office : les champs vides et ceux que le site a changés ; pas une saisie de la personne.
    const picked = new Set(changes.filter((change) => change.status !== "edited").map((change) => change.field));
    const list = h("div", { class: "group" });
    const apply = h("button", { type: "button", class: "btn btn--primary btn--block" });
    const draw = () => {
      replaceChildren(list, changes.map((change) => {
        const on = picked.has(change.field);
        const name = label(item, change.field);
        const box = h("button", {
          type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(on), "aria-label": t("cellar.lmdw.update.take", { field: name }),
          onClick: () => {
            if (on) picked.delete(change.field);
            else picked.add(change.field);
            draw();
          },
        }, icon("check", "icon--sm"));
        return h("div", { class: on ? "pick-row" : "pick-row pick-row--off" }, box,
          h("span", { class: "row__main row__main--col gm-field" },
            h("span", { class: "row__title" }, name),
            h("span", { class: LONG.includes(change.field) ? "small clamp-2" : "small" }, valueText(item, change.field, change.value)),
            change.current != null && h("span", { class: "muted small" }, t("cellar.lmdw.update.current", { value: valueText(item, change.field, change.current) })),
            h("span", { class: change.status === "edited" ? "small warn-text" : "small accent-text" }, t(`cellar.lmdw.update.status.${change.status}`))));
      }));
      apply.disabled = picked.size === 0;
      apply.textContent = picked.size === 0 ? t("cellar.lmdw.update.apply.none")
        : t(picked.size === 1 ? "cellar.lmdw.update.apply.one" : "cellar.lmdw.update.apply.other", { n: picked.size });
    };
    apply.addEventListener("click", async () => {
      apply.disabled = true;
      const photo = changes.find((change) => change.field === "photo");
      const ok = await onApplied(() => applyLmdwUpdate(item.id, [...picked], picked.has("photo") ? photo.value : null));
      if (ok) dialog.close();
      else apply.disabled = false;
    });
    replaceChildren(body,
      h("p", { class: "notice", role: "status" }, t(changes.length === 1 ? "cellar.lmdw.update.found.one" : "cellar.lmdw.update.found.other", { n: changes.length })),
      h("p", {}, t("cellar.lmdw.update.choose")),
      list,
      sameText,
      apply);
    draw();
  }

  start();
  return dialog;
}
