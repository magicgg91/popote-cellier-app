// Poignée pour changer l'ordre d'une liste : glisser à la souris ou au doigt, flèches haut et bas
// au clavier. Sert à l'accueil personnalisé et à l'éditeur de recette (étapes, ingrédients).
import { h, icon } from "./dom.js";

// row : l'élément déplacé pendant le glisser (par défaut, l'ancêtre de la poignée marqué data-reorder-row).
// rows() : toutes les lignes déplaçables, dans l'ordre de la page (elles peuvent être dans
//   plusieurs conteneurs : la ligne lâchée entre deux lignes d'un autre conteneur y entre).
// onStep(-1 | 1) : flèche haut ou bas ; onDrop() : fin du glisser, l'ordre se lit dans la page.
export function reorderHandle({ row, rows, label, focusKey, describedBy, className = "", dragClass = "is-dragging", onStep, onDrop }) {
  const handle = h("button", {
    type: "button",
    class: `icon-btn icon-btn--flat reorder-handle ${className}`.trim(),
    "aria-label": label,
    "aria-describedby": describedBy || null,
    "data-focus-key": focusKey,
  }, icon("grip"));
  handle.addEventListener("keydown", (event) => {
    const step = { ArrowUp: -1, ArrowDown: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    onStep(step);
  });
  // Pas de glisser-déposer natif du navigateur sur la poignée : il couperait le suivi du pointeur.
  handle.addEventListener("dragstart", (event) => event.preventDefault());
  handle.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    const moving = row ?? handle.closest("[data-reorder-row]");
    if (!moving) return;
    moving.classList.add(dragClass);
    // Pas de sélection de texte pendant le glisser (certains navigateurs l'amorcent malgré preventDefault).
    document.documentElement.classList.add("is-reordering");
    // Suivi sur toute la fenêtre : déplacer la ligne dans la page ferait perdre une capture du pointeur.
    const onMove = (e) => {
      const others = rows().filter((other) => other !== moving);
      const before = others.find((other) => {
        const box = other.getBoundingClientRect();
        return e.clientY < box.top + box.height / 2;
      });
      if (before) {
        if (moving.nextElementSibling !== before) before.before(moving);
      } else {
        const last = others.at(-1);
        if (last && last.nextElementSibling !== moving) last.after(moving);
      }
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
      window.removeEventListener("blur", onUp);
      document.documentElement.classList.remove("is-reordering");
      moving.classList.remove(dragClass);
      onDrop();
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    window.addEventListener("blur", onUp);
  });
  return handle;
}

// Déplace un élément d'un tableau ; false si la place visée sort du tableau.
export function moveItem(list, from, to) {
  if (to < 0 || to >= list.length || from === to) return false;
  const [item] = list.splice(from, 1);
  list.splice(to, 0, item);
  return true;
}
