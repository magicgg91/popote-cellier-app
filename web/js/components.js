// Composants partagés entre les vues : choix du thème, de la couleur, des modules.
import { photoUrl } from "./api.js";
import { h, icon } from "./dom.js";
import { getLocale, t } from "./i18n.js";

export const THEMES = [
  { id: "light", icon: "sun" },
  { id: "dark", icon: "moon" },
  { id: "auto", icon: "auto" },
];
const ACCENTS = ["terracotta", "olive", "blue", "plum", "fir", "graphite"];
export const MODULE_ICONS = { recipes: "book", stock: "basket", cellar: "wine", planning: "calendar", meals: "users", assistants: "sparkle" };

// Bloc repliable : l'en-tête (icône, nom, état sur une ligne) reste, le contenu se redessine
// sans refermer le bloc. Réglages › Connexions, fiche d'une bouteille de la cave.
export function fold(id, iconName, title) {
  const state = h("span", { class: "muted small fold__state" });
  const body = h("div", { class: "fold__body stack" });
  const element = h(
    "details",
    { class: "fold", id },
    h("summary", { class: "row fold__head" },
      h("span", { class: "module-icon module-icon--on" }, icon(iconName)),
      h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, title), state),
      icon("chev-d", "muted fold__chev")),
    body,
  );
  return { element, state, body };
}

// Groupe de boutons radio : un seul choix, flèches gauche et droite pour changer.
function radioGroup(label, className, items, current, onChoose) {
  const group = h("div", { role: "radiogroup", "aria-label": label, class: className });
  // Sans choix en cours, le premier reste joignable au clavier.
  const reachable = items.some((item) => item.id === current) ? current : items[0]?.id;
  const buttons = items.map((item) =>
    h(
      "button",
      {
        type: "button",
        role: "radio",
        "aria-checked": String(item.id === current),
        tabindex: item.id === reachable ? "0" : "-1",
        "data-value": item.id,
        "data-focus-key": `${label}:${item.id}`,
        "aria-label": item.ariaLabel,
        class: item.class,
        onClick: () => onChoose(item.id),
      },
      item.content,
    ),
  );
  group.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const index = buttons.findIndex((b) => b.getAttribute("aria-checked") === "true");
    const next = buttons[(index + step + buttons.length) % buttons.length];
    next.focus();
    onChoose(next.dataset.value);
  });
  group.append(...buttons);
  return { group, buttons };
}

// Onglets en haut d'un écran d'ajout (recettes, cave) : tabs = [{ id, icon, text }].
// onSelect(id, focus) reçoit l'onglet choisi : focus vrai au clic (le champ de l'onglet prend la main),
// faux aux flèches gauche et droite (l'onglet garde la main). panel : identifiant du panneau commandé
// par les onglets, ou null s'il n'y en a pas. prefix : début des identifiants des boutons.
export function topTabs({ tabs, current, label, prefix, panel = null, onSelect }) {
  const ids = tabs.map((tab) => tab.id);
  const bar = h(
    "div",
    { class: `segmented import-tabs import-tabs--${tabs.length}`, role: "tablist", "aria-label": label },
    tabs.map((tab) =>
      h("button", {
        type: "button",
        role: "tab",
        id: `${prefix}-${tab.id}`,
        "aria-controls": panel,
        "aria-selected": String(tab.id === current),
        tabindex: tab.id === current ? "0" : "-1",
        onClick: () => onSelect(tab.id, true),
      }, icon(tab.icon, "icon--sm"), h("span", {}, tab.text)),
    ),
  );
  bar.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const selected = bar.querySelector('[aria-selected="true"]')?.id.slice(prefix.length + 1) ?? current;
    const step = event.key === "ArrowRight" ? 1 : ids.length - 1;
    onSelect(ids[(ids.indexOf(selected) + step) % ids.length], false);
    bar.querySelector('[aria-selected="true"]')?.focus();
  });
  return bar;
}

// Marque l'onglet choisi dans une barre déjà affichée.
export function markTopTabs(bar, prefix, current) {
  for (const button of bar.children) {
    const on = button.id === `${prefix}-${current}`;
    button.setAttribute("aria-selected", String(on));
    button.tabIndex = on ? 0 : -1;
  }
}

// Onglet retenu par l'appareil (préférence d'affichage seulement) : allowed, ou fallback.
export function savedTab(key, allowed, fallback) {
  try {
    const saved = localStorage.getItem(key);
    return allowed.includes(saved) ? saved : fallback;
  } catch {
    return fallback;
  }
}

export function rememberTab(key, tab) {
  try {
    localStorage.setItem(key, tab);
  } catch {
    // Préférence d'affichage seulement.
  }
}

// Choix segmenté générique : items = [{ id, content }].
export function segmentedChoice(label, items, current, onChoose) {
  return radioGroup(label, "segmented", items, current, onChoose).group;
}

// Choix dans une liste verticale (une ligne par choix, titre et détail) : items = [{ id, title, detail }].
export function choiceList(label, items, current, onChoose) {
  return radioGroup(
    label,
    "choice-list",
    items.map((item) => ({
      id: item.id,
      class: "choice-list__item",
      content: [
        h("span", { class: "choice-list__mark", "aria-hidden": "true" }),
        h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, item.title), item.detail && h("span", { class: "muted small" }, item.detail)),
      ],
    })),
    current,
    onChoose,
  ).group;
}

export function themePicker(current, onChoose) {
  return radioGroup(
    t("settings.theme"),
    "segmented",
    THEMES.map((theme) => ({ id: theme.id, content: [icon(theme.icon, "icon--sm"), t(`theme.${theme.id}`)] })),
    current,
    onChoose,
  ).group;
}

export function accentPicker(current, onChoose) {
  const { group, buttons } = radioGroup(
    t("settings.accent"),
    "swatches",
    ACCENTS.map((accent) => ({ id: accent, class: "swatch", ariaLabel: t(`accent.${accent}`), content: icon("check") })),
    current,
    onChoose,
  );
  // Chaque pastille avec son nom en dessous.
  group.replaceChildren(
    ...buttons.map((button) => h("div", { class: "swatch-item" }, button, h("span", { "aria-hidden": "true" }, t(`accent.${button.dataset.value}`)))),
  );
  return group;
}

export function moduleSwitch(module, onToggle) {
  const label = t(`module.${module.id}`);
  if (!module.available) return h("span", { class: "badge" }, t("module.coming"));
  return h("button", {
    type: "button",
    role: "switch",
    class: "switch",
    "aria-checked": String(module.enabled),
    "aria-label": label,
    "data-focus-key": `module:${module.id}`,
    onClick: () => onToggle(module.id, !module.enabled),
  });
}

// Date ou heure : le sélecteur du téléphone, posé invisible sur une case qui montre la valeur
// (icône, valeur, chevron), comme dans Listo. Safari iOS ne laisse ni aligner ni centrer son
// propre champ. Le champ garde son id, son étiquette et sa valeur : le formulaire le lit tel quel.
// L'année n'est écrite que si ce n'est pas l'année en cours (« 19 déc. », « 3 mars 2027 »).
const pickerFormats = new Map();
function pickerFormat(options) {
  const key = `${getLocale()}|${JSON.stringify(options)}`;
  if (!pickerFormats.has(key)) pickerFormats.set(key, new Intl.DateTimeFormat(getLocale(), options));
  return pickerFormats.get(key);
}

function pickerText(type, value, now = new Date()) {
  const [a, b, c] = value.split(/[-:]/).map(Number);
  if (type === "time") {
    const time = new Date(2000, 0, 1, a, b);
    return Number.isNaN(time.getTime()) ? value : pickerFormat({ hour: "numeric", minute: "2-digit" }).format(time);
  }
  const day = new Date(a, b - 1, c);
  if (Number.isNaN(day.getTime())) return value;
  const options = { day: "numeric", month: "short" };
  if (a !== now.getFullYear()) options.year = "numeric";
  return pickerFormat(options).format(day);
}

// Liste déroulante : la liste garde son apparence de champ, avec le chevron des champs date et heure.
export function selectBox(select) {
  const small = select.classList.contains("field--small");
  return h("div", { class: small ? "select select--small" : "select" }, select, icon("chev-d", "icon--xs"));
}

export function pickerField(input) {
  const type = input.type === "time" ? "time" : "date";
  const value = h("span", { class: "picker__value" });
  const paint = () => {
    value.textContent = input.value ? pickerText(type, input.value) : t("common.choose");
    value.classList.toggle("picker__value--empty", !input.value);
  };
  input.className = "picker__input";
  input.addEventListener("input", paint);
  input.addEventListener("change", paint);
  input.addEventListener("click", () => {
    try {
      input.showPicker?.();
    } catch {
      // Sélecteur indisponible : le champ reste utilisable au clavier.
    }
  });
  paint();
  return h(
    "div",
    { class: "picker" },
    h("span", { class: "field picker__face", "aria-hidden": "true" }, icon(type === "time" ? "clock" : "calendar", "icon--sm"), value, icon("chev-d", "icon--xs")),
    input,
  );
}

// Photo agrandie : plein écran sur fond sombre ; un appui n'importe où, Échap ou la croix la referme.
export function showPhoto(photoId, label) {
  const dialog = h(
    "dialog",
    { class: "photo-viewer", "aria-label": label },
    h("img", { class: "photo-viewer__img", src: photoUrl(photoId), alt: label }),
    h("button", { type: "button", class: "icon-btn icon-btn--glass photo-viewer__close", "aria-label": t("common.close") }, icon("close")),
  );
  dialog.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

// Miniature qui s'ouvre en grand d'un appui : `className` garde le dessin de l'image.
export function photoButton(photoId, className, label) {
  return h("button", { type: "button", class: "photo-button", "aria-label": t("photo.enlarge"), onClick: () => showPhoto(photoId, label) },
    h("img", { class: className, src: photoUrl(photoId, "thumb"), alt: "" }));
}
