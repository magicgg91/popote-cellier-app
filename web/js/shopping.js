// Liste de courses copiée, à coller dans la saisie multi-articles de Listo :
// « crème fraîche 20 cl ; lardons 200 g ». Repli tant que la liaison avec Listo
// n'existe pas. Commun aux recettes et au stock, sans supposer l'autre module actif.
import { h, icon } from "./dom.js";
import { t } from "./i18n.js";

export const lower = (name) => name.charAt(0).toLocaleLowerCase() + name.slice(1);

// Une ligne : le nom, puis la quantité si elle est connue.
export function shoppingLine(name, amount) {
  return [lower(name), amount].filter(Boolean).join(" ");
}

export function shoppingText(lines) {
  return lines.filter(Boolean).join(" ; ");
}

// Bouton « Copier la liste de courses » ; lines() donne les lignes au moment du clic.
export function copyButton(lines, toast, extraClass = "btn--primary btn--lg") {
  return h("button", { type: "button", class: `btn btn--block ${extraClass}`, onClick: async () => {
    try {
      await navigator.clipboard.writeText(shoppingText(lines()));
      toast(t("shopping.copied"));
    } catch {
      toast(t("shopping.copy_failed"));
    }
  } }, icon("copy"), t("shopping.copy"));
}
