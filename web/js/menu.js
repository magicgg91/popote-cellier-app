// Petit menu déroulant accroché à un bouton (⋯, foyer, options) : une courte liste, sans fenêtre.
// Se ferme au choix d'une entrée, à Échap, à Tab, à un toucher ailleurs, au défilement de la page.
import { h, icon } from "./dom.js";
import { t } from "./i18n.js";

// items : liste d'entrées ; les entrées fausses sont ignorées.
//   { icon, text, hint, href, external }      lien (external : autre site, nouvel onglet)
//   { icon, text, hint, onSelect, danger }     action
//   { ..., checked: true | false }             choix exclusif (coche sur le choix en cours)
//   { text, checked, toggle: true, onSelect }  case à cocher : le menu reste ouvert et se redessine
//   { heading: "Trier par" }                   intitulé d'un groupe
//   { separator: true }                        trait de séparation
// Une fonction qui rend cette liste est relue à chaque ouverture (entrées qui vont et viennent).
export function actionMenu({ label, items, buttonClass = "icon-btn icon-btn--glass", buttonIcon = "more" }) {
  const trigger = h("button", { type: "button", class: buttonClass, "aria-label": label }, icon(buttonIcon));
  return attachMenu(trigger, { label, items });
}

// Accroche le menu à un bouton déjà construit (texte, icônes) ; rend ce bouton.
// direct() : appelée à l'appui ; si elle rend vrai, elle a fait l'action et le menu ne s'ouvre pas.
// onClose() : appelée quand le menu se referme.
export function attachMenu(trigger, { label, items, direct = null, onClose = null }) {
  trigger.setAttribute("aria-haspopup", "menu");
  trigger.setAttribute("aria-expanded", "false");
  let menu = null;
  let cleanup = null;

  function close(refocus) {
    if (!menu) return;
    cleanup();
    menu.remove();
    menu = null;
    trigger.setAttribute("aria-expanded", "false");
    if (refocus) trigger.focus();
    onClose?.();
  }

  function entry(item) {
    if (item.separator) return h("div", { class: "action-menu__sep", role: "separator" });
    const choice = typeof item.checked === "boolean";
    const props = {
      role: item.toggle ? "menuitemcheckbox" : choice ? "menuitemradio" : "menuitem",
      "aria-checked": choice ? String(item.checked) : null,
      tabindex: "-1",
      class: `action-menu__item${item.danger ? " action-menu__item--danger" : ""}`,
    };
    const text = item.hint
      ? h("span", { class: "action-menu__text" }, h("span", { text: item.text }), h("span", { class: "muted small", text: item.hint }))
      : h("span", { text: item.text });
    if (item.toggle) {
      return h("button", { ...props, type: "button", onClick: (event) => { const at = entries.indexOf(event.currentTarget); item.onSelect(); fill(at); } },
        h("span", { class: "action-menu__box", "aria-hidden": "true" }, item.checked && icon("check", "icon--sm")), text);
    }
    const content = [item.icon && icon(item.icon), text, item.checked && icon("check", "icon--sm action-menu__end accent-text")];
    if (item.href) {
      const target = item.external ? { target: "_blank", rel: "noopener noreferrer" } : {};
      return h("a", { ...props, ...target, href: item.href, onClick: () => close(false) }, content, item.external && icon("ext-link", "icon--xs action-menu__end"));
    }
    return h("button", { ...props, type: "button", onClick: () => { close(true); item.onSelect(); } }, content);
  }

  let entries = [];
  const focusAt = (index) => entries[(index + entries.length) % entries.length].focus();

  // Contenu du menu, relu de `items` ; `focus` : rang de l'entrée à reprendre (après une case cochée).
  function fill(focus = -1) {
    // Un intitulé ouvre un groupe (role=group) jusqu'au prochain trait ou intitulé.
    const nodes = [];
    let group = null;
    for (const item of (typeof items === "function" ? items() : items).filter(Boolean)) {
      if (item.heading) {
        group = h("div", { role: "group", "aria-label": item.heading }, h("div", { class: "action-menu__heading", "aria-hidden": "true" }, item.heading));
        nodes.push(group);
      } else if (item.separator) {
        group = null;
        nodes.push(entry(item));
      } else (group ? group.append(entry(item)) : nodes.push(entry(item)));
    }
    menu.replaceChildren(...nodes);
    entries = [...menu.querySelectorAll("[tabindex='-1']")];
    if (focus >= 0) focusAt(focus);
  }

  function open() {
    menu = h("div", { class: "action-menu", role: "menu", "aria-label": label });
    fill();
    // Sous le bouton, aligné sur son bord le plus proche du milieu de l'écran ; défile s'il est long.
    const box = trigger.getBoundingClientRect();
    const width = document.documentElement.clientWidth;
    menu.style.top = `${Math.round(box.bottom + 4)}px`;
    menu.style.maxHeight = `${Math.max(160, Math.round(window.innerHeight - box.bottom - 16))}px`;
    if (box.left + box.width / 2 < width / 2) menu.style.left = `${Math.max(8, Math.round(box.left))}px`;
    else menu.style.right = `${Math.max(8, Math.round(width - box.right))}px`;
    document.body.append(menu);
    trigger.setAttribute("aria-expanded", "true");
    menu.addEventListener("keydown", (event) => {
      const current = entries.indexOf(document.activeElement);
      const moves = { ArrowDown: current + 1, ArrowUp: current - 1, Home: 0, End: entries.length - 1 };
      if (event.key in moves) {
        event.preventDefault();
        focusAt(moves[event.key]);
      } else if (event.key === "Escape" || event.key === "Tab") {
        event.preventDefault();
        close(true);
      }
    });
    const outside = (event) => {
      if (!menu.contains(event.target) && !trigger.contains(event.target)) close(false);
    };
    const away = (event) => {
      if (event?.type === "scroll" && menu.contains(event.target)) return;
      close(false);
    };
    document.addEventListener("pointerdown", outside, true);
    window.addEventListener("scroll", away, true);
    window.addEventListener("resize", away);
    window.addEventListener("hashchange", away);
    cleanup = () => {
      document.removeEventListener("pointerdown", outside, true);
      window.removeEventListener("scroll", away, true);
      window.removeEventListener("resize", away);
      window.removeEventListener("hashchange", away);
    };
    const checked = entries.findIndex((node) => node.getAttribute("role") === "menuitemradio" && node.getAttribute("aria-checked") === "true");
    focusAt(Math.max(0, checked));
  }

  trigger.addEventListener("click", () => {
    if (menu) close(true);
    else if (!direct?.()) open();
  });
  trigger.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" && !menu) {
      event.preventDefault();
      open();
    }
  });
  return trigger;
}

// Entrées du choix de foyer : un foyer par ligne (coche sur celui affiché), puis « Foyers » si manage.
// link(id) donne l'adresse d'un foyer ; à défaut, onChoose(id) est appelé.
export function householdItems(households, currentId, { link, onChoose, manage = false }) {
  return [
    ...households.map((item) => ({
      text: item.name,
      hint: item.access === "read" ? t("stock.read_only") : null,
      checked: item.id === currentId,
      ...(link ? { href: link(item.id) } : { onSelect: () => onChoose(item.id) }),
    })),
    manage && { separator: true },
    manage && { icon: "users", text: t("households.title"), href: "#/reglages/foyers" },
  ];
}
