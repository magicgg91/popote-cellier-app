// Liste de courses : envoyée à Listo (si le compte a relié son Listo) ou copiée, à coller
// dans la saisie multi-articles de Listo : « crème fraîche 20 cl ; lardons 200 g ».
// Commun aux recettes et au stock, sans supposer l'autre module actif.
import { h, icon } from "./dom.js";
import { t } from "./i18n.js";
import { listoAvailable, listoButton } from "./listo.js";

export const lower = (name) => name.charAt(0).toLocaleLowerCase() + name.slice(1);
export const upper = (name) => name.charAt(0).toLocaleUpperCase() + name.slice(1);

// Une ligne : le nom, puis la quantité si elle est connue.
export function shoppingLine(name, amount) {
  return [lower(name), amount].filter(Boolean).join(" ");
}

export function shoppingText(lines) {
  return lines.filter(Boolean).join(" ; ");
}

// Bouton « Copier la liste de courses » ; lines() donne les lignes au moment du clic.
// separator : « ; » pour la saisie multi-articles de Listo, un retour à la ligne pour une liste à lire.
export function copyButton(lines, toast, extraClass = "btn--primary btn--lg", label = "shopping.copy", separator = null, copied = "shopping.copied") {
  return h("button", { type: "button", class: `btn btn--block ${extraClass}`, onClick: async () => {
    try {
      await navigator.clipboard.writeText(separator == null ? shoppingText(lines()) : lines().filter(Boolean).join(separator));
      toast(t(copied));
    } catch {
      toast(t("shopping.copy_failed"));
    }
  } }, icon("copy"), t(label));
}

// Les boutons d'une liste de courses : « Envoyer à Listo » puis « Copier la liste », ou la copie seule.
// items() : [{ name, amount }] au moment de l'appui ; buttons : à désactiver quand rien n'est choisi.
export function shoppingActions(items, context) {
  const withListo = listoAvailable(context.profile);
  const copy = copyButton(() => items().map((item) => shoppingLine(item.name, item.amount)), context.toast,
    withListo ? "btn--secondary" : "btn--primary btn--lg", withListo ? "shopping.copy.short" : "shopping.copy");
  if (!withListo) return { node: copy, buttons: [copy] };
  const send = listoButton(() => items().map((item) => ({ name: upper(item.name), quantity: item.amount || "" })), context);
  return { node: h("div", { class: "button-pair" }, send, copy), buttons: [send, copy] };
}
