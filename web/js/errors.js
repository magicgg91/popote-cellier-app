// Messages d'erreur des appels à l'API, communs à tous les écrans.
import { ApiError } from "./api.js";
import { t } from "./i18n.js";

// Le message traduit pour le code renvoyé par le serveur (« <domaine>.error.<code> ») s'il
// existe ; sinon « pas de réseau » si l'appel n'a pas abouti, sinon `fallback`.
// `params` complète les paramètres du message (le détail renvoyé par le serveur y est déjà).
export function apiErrorText(error, domain, { fallback = "error.server", params = {} } = {}) {
  const detail = error instanceof ApiError ? error.detail : null;
  const code = detail && typeof detail === "object" ? detail.code : null;
  const key = `${domain}.error.${code}`;
  if (code && t(key) !== key) return t(key, { ...detail, ...params });
  // fetch a échoué : pas de réseau (et la modification n'est pas de celles qui attendent).
  if (error instanceof TypeError) return t("offline.unavailable");
  return t(fallback);
}

// Lance l'action ; en cas d'échec, montre le message et renvoie null.
export async function attempt(action, toast, describe) {
  try {
    return await action();
  } catch (error) {
    toast(describe(error));
    return null;
  }
}
