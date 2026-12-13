// Petit menu déroulant accroché à un bouton (⋯) : une courte liste d'actions, sans fenêtre.
// Se ferme au choix d'une action, à Échap, à Tab, à un toucher ailleurs, au défilement.
import { h, icon } from "./dom.js";

// items : [{ icon, text, href, external } | { icon, text, onSelect, danger }] ; les entrées fausses sont ignorées.
// Une fonction qui rend cette liste est relue à chaque ouverture (entrées qui vont et viennent).
export function actionMenu({ label, items, buttonClass = "icon-btn icon-btn--glass", buttonIcon = "more" }) {
  const trigger = h("button", {
    type: "button",
    class: buttonClass,
    "aria-label": label,
    "aria-haspopup": "menu",
    "aria-expanded": "false",
  }, icon(buttonIcon));
  let menu = null;
  let cleanup = null;

  function close(refocus) {
    if (!menu) return;
    cleanup();
    menu.remove();
    menu = null;
    trigger.setAttribute("aria-expanded", "false");
    if (refocus) trigger.focus();
  }

  function open() {
    const entries = (typeof items === "function" ? items() : items).filter(Boolean).map((item) => {
      const props = { role: "menuitem", tabindex: "-1", class: `action-menu__item${item.danger ? " action-menu__item--danger" : ""}` };
      const content = [icon(item.icon), h("span", { text: item.text })];
      // external : page d'un autre site, ouverte dans un nouvel onglet.
      if (item.href) {
        const target = item.external ? { target: "_blank", rel: "noopener noreferrer" } : {};
        return h("a", { ...props, ...target, href: item.href, onClick: () => close(false) }, content, item.external && icon("ext-link", "icon--xs action-menu__ext"));
      }
      return h("button", { ...props, type: "button", onClick: () => { close(true); item.onSelect(); } }, content);
    });
    menu = h("div", { class: "action-menu", role: "menu", "aria-label": label }, entries);
    const box = trigger.getBoundingClientRect();
    menu.style.top = `${Math.round(box.bottom + 4)}px`;
    menu.style.right = `${Math.max(8, Math.round(document.documentElement.clientWidth - box.right))}px`;
    document.body.append(menu);
    trigger.setAttribute("aria-expanded", "true");

    const focusAt = (index) => entries[(index + entries.length) % entries.length].focus();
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
    const away = () => close(false);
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
    focusAt(0);
  }

  trigger.addEventListener("click", () => (menu ? close(true) : open()));
  trigger.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" && !menu) {
      event.preventDefault();
      open();
    }
  });
  return trigger;
}
