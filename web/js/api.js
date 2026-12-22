// Accès à l'API JSON. Une réponse 401 signifie « pas connecté ».
// Sans réseau, quelques modifications sont mises en attente sur l'appareil (offline.js).
import { cancelLocally, queueWrite, received } from "./offline.js";

export class ApiError extends Error {
  constructor(status, detail) {
    super(typeof detail === "string" ? detail : `Erreur ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

// Délais : une lecture répond vite ; une écriture peut appeler un service tiers (lecture
// par IA, import, Listo) et a plus de temps. Au-delà, l'appel est abandonné.
const READ_TIMEOUT = 20000;
const WRITE_TIMEOUT = 120000;
const timeoutSignal = (ms) => (typeof AbortSignal !== "undefined" && AbortSignal.timeout ? AbortSignal.timeout(ms) : undefined);

// Session expirée ou fermée ailleurs : l'application revient à l'écran de connexion.
function signedOutElsewhere(path) {
  if (path.startsWith("/api/") && path !== "/api/me") window.dispatchEvent(new CustomEvent("popote:unauthorized"));
}

export async function api(path, { method = "GET", body, timeout } = {}) {
  const options = { method, headers: { Accept: "application/json" }, credentials: "same-origin" };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  if (method !== "GET") {
    const cancelled = cancelLocally(path, method);
    if (cancelled) return cancelled;
  }
  options.signal = timeoutSignal(timeout ?? (method === "GET" ? READ_TIMEOUT : WRITE_TIMEOUT));
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    // Délai dépassé : le serveur a peut-être reçu l'écriture, on ne la rejoue pas.
    if (error?.name === "TimeoutError") throw new ApiError(0, "timeout");
    // Pas de réseau : une modification permise est gardée et la fiche à jour renvoyée.
    const queued = method !== "GET" && queueWrite(path, method, body);
    if (queued) return queued;
    // Marque l'échec comme réseau : l'écran d'erreur le distingue d'une erreur du code.
    if (error && typeof error === "object") error.network = true;
    throw error;
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401) signedOutElsewhere(path);
    throw new ApiError(response.status, data?.detail);
  }
  return received(path, method, response, data);
}

export const getProfile = () => api("/api/me");
export const saveSettings = (changes) => api("/api/me/settings", { method: "PATCH", body: changes });
export const saveModule = (id, enabled) => api(`/api/me/modules/${id}`, { method: "PUT", body: { enabled } });
export const logout = () => api("/auth/logout", { method: "POST" });

// --- Recettes
export const recipesMeta = () => api("/api/recipes/meta");
export const listRecipes = (params = {}) => {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== "" && value != null && value !== false));
  return api(`/api/recipes?${query}`);
};
export const getRecipe = (id) => api(`/api/recipes/${id}`);
export const createRecipe = (recipe) => api("/api/recipes", { method: "POST", body: recipe });
export const updateRecipe = (id, recipe) => api(`/api/recipes/${id}`, { method: "PUT", body: recipe });
export const deleteRecipe = (id) => api(`/api/recipes/${id}`, { method: "DELETE" });
export const updatePersonal = (id, changes) => api(`/api/recipes/${id}/me`, { method: "PATCH", body: changes });
export const addCooked = (id, date) => api(`/api/recipes/${id}/cooked`, { method: "POST", body: { date } });
export const deleteCooked = (id, entry) => api(`/api/recipes/${id}/cooked/${entry}`, { method: "DELETE" });
export const parseIngredients = (text) => api("/api/recipes/parse-ingredients", { method: "POST", body: { text } });

// --- Import : renvoie un brouillon à relire, rien n'est enregistré.
export const importFromUrl = (url) => api("/api/import/url", { method: "POST", body: { url } });
export const importFromText = (text) => api("/api/import/text", { method: "POST", body: { text } });
export const recentImports = () => api("/api/import/recent");
// Recettes trouvées sur les sites sources (une page de résultats par site), miniatures servies par Popote.
export const searchRecipesOnline = (q, sites) => {
  const query = new URLSearchParams([["q", q], ...sites.map((site) => ["sites", site])]);
  return api(`/api/import/search?${query}`);
};
export const recipeThumbUrl = (url) => `/api/import/thumb?${new URLSearchParams({ url })}`;
export const importReading = () => api("/api/import/reading");
export const importFromPhotos = (photoIds) => api("/api/import/photos", { method: "POST", body: { photo_ids: photoIds } });
// PDF envoyé tel quel : lu en mémoire sur le serveur, jamais gardé.
export async function importFromPdf(file) {
  const response = await fetch("/api/import/pdf", {
    method: "POST",
    signal: timeoutSignal(WRITE_TIMEOUT),
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": "application/pdf" },
    body: file,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data?.detail);
  return data;
}

// Import d'un tableur dans la cave : le fichier est envoyé tel quel, lu en mémoire et jamais gardé.
export async function readCellarFile(file) {
  const response = await fetch("/api/cellar/import/read", {
    method: "POST",
    signal: timeoutSignal(WRITE_TIMEOUT),
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data?.detail);
  return data;
}
export const previewCellarImport = (body) => api("/api/cellar/import/preview", { method: "POST", body });
export const importCellar = (body) => api("/api/cellar/import", { method: "POST", body });

// --- Photos : le fichier est envoyé tel quel, le serveur le redimensionne.
export async function uploadPhoto(file) {
  const response = await fetch("/api/photos", {
    method: "POST",
    signal: timeoutSignal(WRITE_TIMEOUT),
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data?.detail);
  return data;
}
// Restauration (administrateurs) : l'archive est envoyée telle quelle, avec la progression.
export const getRestore = () => api("/api/admin/restore");
export function uploadRestore(file, onProgress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", "/api/admin/restore/upload");
    request.setRequestHeader("Accept", "application/json");
    request.setRequestHeader("Content-Type", "application/zip");
    request.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded / event.total);
    });
    request.addEventListener("load", () => {
      let data = null;
      try {
        data = JSON.parse(request.responseText);
      } catch {
        // Réponse vide ou illisible : l'état HTTP suffit.
      }
      if (request.status >= 200 && request.status < 300) resolve(data);
      else reject(new ApiError(request.status, data?.detail));
    });
    request.addEventListener("error", () => reject(new ApiError(0, null)));
    request.send(file);
  });
}
export const discardRestoreUpload = (token) => api(`/api/admin/restore/upload/${encodeURIComponent(token)}`, { method: "DELETE" });
export const restoreArchive = (token, keepCopy) => api("/api/admin/restore", { method: "POST", body: { token, keep_copy: keepCopy, confirm: true } });
export const revertRestore = (name) => api(`/api/admin/restore/backups/${encodeURIComponent(name)}/revert`, { method: "POST", body: { confirm: true } });
export const photoUrl = (id, size = "full") => `/api/photos/${id}${size === "thumb" ? "?size=thumb" : ""}`;

// --- Accueil
export const getHome = (day) => api(`/api/home?day=${encodeURIComponent(day)}`);
export const getTiles = () => api("/api/me/tiles");
export const saveTiles = (tiles) => api("/api/me/tiles", { method: "PUT", body: { tiles } });
export const resetTiles = () => api("/api/me/tiles", { method: "DELETE" });

// --- Connexion (sans session) : premier admin, mot de passe, code, nouveau mot de passe.
export const authStatus = () => api("/api/auth/status");
export const setupAdmin = (body) => api("/api/auth/setup", { method: "POST", body });
export const passwordLogin = (username, password) => api("/api/auth/login", { method: "POST", body: { username, password } });
export const sendCode = (code) => api("/api/auth/code", { method: "POST", body: { code } });
export const sendNewPassword = (password) => api("/api/auth/new-password", { method: "POST", body: { password } });

// --- Mon compte : mot de passe et double authentification.
export const getAccount = () => api("/api/me/account");
export const changePassword = (current, password) => api("/api/me/password", { method: "POST", body: { current, password } });
export const totpSetup = (password = "") => api("/api/me/totp/setup", { method: "POST", body: { password } });
export const oidcLink = (password) => api("/api/me/oidc/link", { method: "POST", body: { password } });
export const closeOtherSessions = () => api("/api/me/sessions/close-others", { method: "POST" });
export const totpEnable = (code) => api("/api/me/totp/enable", { method: "POST", body: { code } });
export const totpDisable = (code) => api("/api/me/totp/disable", { method: "POST", body: { code } });
export const totpRecovery = (code) => api("/api/me/totp/recovery", { method: "POST", body: { code } });

// --- Administration des comptes.
export const adminAccounts = () => api("/api/admin/accounts");
export const adminCreate = (body) => api("/api/admin/accounts", { method: "POST", body });
export const adminChange = (id, changes) => api(`/api/admin/accounts/${id}`, { method: "PATCH", body: changes });
export const adminResetPassword = (id) => api(`/api/admin/accounts/${id}/password`, { method: "POST" });
export const adminDisableTotp = (id) => api(`/api/admin/accounts/${id}/totp`, { method: "DELETE" });
export const adminUnlinkOidc = (id) => api(`/api/admin/accounts/${id}/oidc`, { method: "DELETE" });
// Suppression définitive : « confirm » recopie l'identifiant du compte.
export const adminDelete = (id, confirm) => api(`/api/admin/accounts/${id}`, { method: "DELETE", body: { confirm } });
export const adminAccept = (id, body) => api(`/api/admin/requests/${id}/accept`, { method: "POST", body });
export const adminRefuse = (id) => api(`/api/admin/requests/${id}/refuse`, { method: "POST" });
export const adminGrantModule = (id, module, allowed) => api(`/api/admin/accounts/${id}/modules/${module}`, { method: "PUT", body: { allowed } });
export const getAbout = () => api("/api/about");
export const getChangelog = () => api("/api/changelog");
export const getUpcomingChangelog = () => api("/api/changelog/upcoming");
export const markChangelog = (change) => api("/api/me/changelog", { method: "POST", body: change });
export const getUpdate = () => api("/api/about/update");
export const checkUpdate = () => api("/api/about/update", { method: "POST" });

// --- Stock : le jour de l'appareil sert aux alertes « bientôt périmé ».
const withQuery = (path, params) => {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== "" && value != null));
  return query.size ? `${path}?${query}` : path;
};
export const getStock = (params = {}) => api(withQuery("/api/stock", params));
export const searchStock = (q, day, limit = 5) => api(withQuery("/api/stock/search", { q, day, limit }));
export const getStockProduct = (id, day) => api(withQuery(`/api/stock/products/${id}`, { day }));
export const createStockProduct = (body) => api("/api/stock/products", { method: "POST", body });
export const updateStockProduct = (id, body) => api(`/api/stock/products/${id}`, { method: "PUT", body });
export const deleteStockProduct = (id) => api(`/api/stock/products/${id}`, { method: "DELETE" });
export const addStockLot = (id, lot) => api(`/api/stock/products/${id}/lots`, { method: "POST", body: lot });
export const updateStockLot = (id, lot) => api(`/api/stock/lots/${id}`, { method: "PUT", body: lot });
export const deleteStockLot = (id) => api(`/api/stock/lots/${id}`, { method: "DELETE" });
export const addStockEquivalence = (id, value) => api(`/api/stock/products/${id}/equivalences`, { method: "POST", body: value });
export const updateStockEquivalence = (id, value) => api(`/api/stock/equivalences/${id}`, { method: "PUT", body: value });
export const deleteStockEquivalence = (id) => api(`/api/stock/equivalences/${id}`, { method: "DELETE" });
export const getStockLocations = (household) => api(`/api/stock/locations?household=${household}`);
export const addStockLocation = (household, name) => api("/api/stock/locations", { method: "POST", body: { household_id: household, name } });
export const renameStockLocation = (id, name) => api(`/api/stock/locations/${id}`, { method: "PATCH", body: { name } });
export const deleteStockLocation = (id) => api(`/api/stock/locations/${id}`, { method: "DELETE" });
export const lookupBarcode = (code, household) => api(withQuery(`/api/stock/barcode/${encodeURIComponent(code)}`, { household }));
export const previewQuickStock = (household, text) => api("/api/stock/quick/preview", { method: "POST", body: { household_id: household, text } });
export const addQuickStock = (household, items, day) => api(withQuery("/api/stock/quick", { day }), { method: "POST", body: { household_id: household, items } });
export const getRecipeStock = (id, params = {}) => api(withQuery(`/api/stock/recipe/${id}`, params));
export const getStockSuggestions = (household, day) => api(withQuery("/api/stock/suggestions", { household, day }));
export const rememberIngredient = (household, ingredient, productId) => api("/api/stock/links", { method: "PUT", body: { household_id: household, ingredient, product_id: productId } });
export const forgetIngredient = (household, ingredient) => api(withQuery("/api/stock/links", { household, ingredient }), { method: "DELETE" });
export const deductStock = (household, items, recipe = null) => api("/api/stock/deduct", { method: "POST", body: { household_id: household, recipe_id: recipe, items } });
export const createHousehold = (name) => api("/api/households", { method: "POST", body: { name } });

// --- Listo (liaison par compte ; les jetons restent sur le serveur)
export const getListo = () => api("/api/listo");
// Assistants IA (porte MCP) : demande d'accord, connexions et leur journal.
export const getAssistantRequest = (id) => api(`/api/mcp/requests/${encodeURIComponent(id)}`);
export const approveAssistant = (id, body) => api(`/api/mcp/requests/${encodeURIComponent(id)}/approve`, { method: "POST", body });
export const refuseAssistant = (id) => api(`/api/mcp/requests/${encodeURIComponent(id)}/refuse`, { method: "POST" });
export const getAssistants = () => api("/api/mcp/connections");
export const updateAssistant = (id, body) => api(`/api/mcp/connections/${id}`, { method: "PUT", body });
export const disconnectAssistant = (id) => api(`/api/mcp/connections/${id}`, { method: "DELETE" });
export const disconnectAllAssistants = () => api("/api/mcp/connections", { method: "DELETE" });
export const getAssistantLog = (id) => api(`/api/mcp/connections/${id}/log`);
export const saveListoUrl = (url) => api("/api/listo/url", { method: "PUT", body: { url } });
export const connectListo = () => api("/api/listo/connect", { method: "POST" });
export const disconnectListo = () => api("/api/listo/disconnect", { method: "POST" });
export const resumeListo = () => api("/api/listo/resume", { method: "POST" });
export const listoLists = (names) => api("/api/listo/lists", { method: "POST", body: { names } });
// queue : si Listo ne répond pas, le serveur garde l'envoi, qui repartira tout seul.
export const listoShoppingLists = () => api("/api/listo/shopping-lists");
export const listoTile = (list) => api(`/api/listo/tile?list=${encodeURIComponent(list || "")}`);
export const listoSend = (items, queue = false) => api("/api/listo/send", { method: "POST", body: { items, queue } });
export const listoQueue = () => api("/api/listo/queue");
export const listoEnqueue = (items) => api("/api/listo/queue", { method: "POST", body: { items } });
export const listoRetry = () => api("/api/listo/queue/retry", { method: "POST" });
export const listoCancel = (id) => api(`/api/listo/queue/${id}`, { method: "DELETE" });

// --- Cave : le jour de l'appareil sert aux fenêtres de dégustation et aux dates de sortie.
export const getCellarStats = (params = {}) => api(withQuery("/api/stats/cellar", params));
export const getRecipeStats = (params = {}) => api(withQuery("/api/stats/recipes", params));
export const getCellar = (params = {}) => api(withQuery("/api/cellar", params));
export const searchCellar = (q, day, limit = 5) => api(withQuery("/api/cellar/search", { q, day, limit }));
export const getCellarItem = (id, day) => api(withQuery(`/api/cellar/items/${id}`, { day }));
export const createCellarItem = (body, day) => api(withQuery("/api/cellar/items", { day }), { method: "POST", body });
export const updateCellarItem = (id, body, day) => api(withQuery(`/api/cellar/items/${id}`, { day }), { method: "PUT", body });
export const deleteCellarItem = (id) => api(`/api/cellar/items/${id}`, { method: "DELETE" });
// Accords recette ↔ vin (modules Cave et Recettes).
export const getRecipeWines = (id, day, limit = 3) => api(withQuery(`/api/cellar/pairing/recipe/${id}`, { day, limit }));
export const getWineRecipes = (id, day, limit = 5) => api(withQuery(`/api/cellar/items/${id}/recipes`, { day, limit }));
// Recettes ↔ cave : bouteilles d'un ingrédient, choix retenu par foyer, recettes d'une bouteille.
export const getIngredientBottles = (params) => api(withQuery("/api/cellar/ingredient", params));
export const rememberBottle = (household, ingredient, itemId) => api("/api/cellar/links", { method: "PUT", body: { household_id: household, ingredient, item_id: itemId } });
export const forgetBottle = (household, ingredient) => api(withQuery("/api/cellar/links", { household, ingredient }), { method: "DELETE" });
export const getBottleUses = (id, day) => api(withQuery(`/api/cellar/items/${id}/uses`, { day }));
export const getRecipeFamilies = (id) => api(`/api/recipes/${id}/families`);
export const saveRecipeFamilies = (id, families) => api(`/api/recipes/${id}/families`, { method: "PUT", body: { families } });
export const setCellarRebuy = (id, on, day) => api(withQuery(`/api/cellar/items/${id}/rebuy`, { day }), { method: "PUT", body: { on } });
export const reviewCellarItem = (id, body, day) => api(withQuery(`/api/cellar/items/${id}/review`, { day }), { method: "PUT", body });
export const addCellarTasting = (id, body, day) => api(withQuery(`/api/cellar/items/${id}/tastings`, { day }), { method: "POST", body });
export const updateCellarTasting = (id, body, day) => api(withQuery(`/api/cellar/tastings/${id}`, { day }), { method: "PUT", body });
export const deleteCellarTasting = (id, day) => api(withQuery(`/api/cellar/tastings/${id}`, { day }), { method: "DELETE" });
export const addCellarBottles = (id, bottles, day) => api(withQuery(`/api/cellar/items/${id}/bottles`, { day }), { method: "POST", body: { bottles } });
export const updateCellarBottle = (id, body, day) => api(withQuery(`/api/cellar/bottles/${id}`, { day }), { method: "PUT", body });
export const swapCellarBottles = (id, otherId) => api(`/api/cellar/bottles/${id}/swap`, { method: "POST", body: { other_id: otherId } });
export const openCellarBottle = (id, day) => api(withQuery(`/api/cellar/bottles/${id}/open`, { day }), { method: "POST" });
export const setCellarBottleLevel = (id, level, day) => api(withQuery(`/api/cellar/bottles/${id}/level`, { day }), { method: "PUT", body: { level } });
export const takeOutCellarBottle = (id, body, day) => api(withQuery(`/api/cellar/bottles/${id}/out`, { day }), { method: "POST", body });
export const restoreCellarBottle = (id, day, slot = null) => api(withQuery(`/api/cellar/bottles/${id}/restore`, { day }), { method: "POST", ...(slot && { body: slot }) });
export const deleteCellarBottle = (id, day) => api(withQuery(`/api/cellar/bottles/${id}`, { day }), { method: "DELETE" });
export const getCellarPlaces = (household) => api(`/api/cellar/places?household=${household}`);
export const getCellarPlace = (id) => api(`/api/cellar/places/${id}`);
export const addCellarPlace = (body) => api("/api/cellar/places", { method: "POST", body });
export const updateCellarPlace = (id, body) => api(`/api/cellar/places/${id}`, { method: "PUT", body });
export const deleteCellarPlace = (id) => api(`/api/cellar/places/${id}`, { method: "DELETE" });
export const getCellarSettings = () => api("/api/cellar/settings");
export const saveCellarSettings = (body) => api("/api/cellar/settings", { method: "PUT", body });
// Sites de fiches (`site` : "lmdw" pour La Maison du Whisky (whisky.fr), "wdm" pour Whiskies du Monde, "untappd", "vandb").
export const readSite = (site, household, url) => api(`/api/cellar/${site}`, { method: "POST", body: { household_id: household, url } });
// Chercher en ligne : sur plusieurs sites à la fois, puis lire les fiches d'une même bouteille.
export const lookupSites = (household, { query = "", producer = "", name = "", type = "", sites = [] }) =>
  api("/api/cellar/lookup", { method: "POST", body: { household_id: household, query, producer, name, type, sites } });
// Compléter depuis… : fiches de plusieurs sites relues pour une fiche enregistrée.
export const checkLookupUpdate = (id, urls) => api(`/api/cellar/items/${id}/lookup/check`, { method: "POST", body: { urls } });
export const applyLookupUpdate = (id, urls, fields, photoId, day) =>
  api(withQuery(`/api/cellar/items/${id}/lookup/apply`, { day }), { method: "POST", body: { urls, fields, photo_id: photoId } });
export const readLookup = (household, urls) => api("/api/cellar/lookup/read", { method: "POST", body: { household_id: household, urls } });
export const siteThumbUrl = (site, url) => withQuery(`/api/cellar/${site}/thumb`, { url });
// `url` : fiche choisie après une recherche, relue puis reliée à la bouteille.
export const checkSiteUpdate = (site, id, url = null) => api(`/api/cellar/items/${id}/${site}/check`, { method: "POST", body: url ? { url } : undefined });
export const applySiteUpdate = (site, id, fields, photoId, day, url = null) =>
  api(withQuery(`/api/cellar/items/${id}/${site}/apply`, { day }), { method: "POST", body: { fields, photo_id: photoId, ...(url ? { url } : {}) } });
export const readCellarLabel = (household, photoId) => api("/api/cellar/label", { method: "POST", body: { household_id: household, photo_id: photoId } });
export const lookupCellarBarcode = (code, household) => api(withQuery(`/api/cellar/barcode/${encodeURIComponent(code)}`, { household }));

// --- GrapeMinds : la clé reste sur le serveur ; l'interface n'en voit que les 4 derniers caractères.
export const getGrapeMindsKey = () => api("/api/me/grapeminds");
export const saveGrapeMindsKey = (key) => api("/api/me/grapeminds", { method: "PUT", body: { api_key: key } });
export const deleteGrapeMindsKey = () => api("/api/me/grapeminds", { method: "DELETE" });
export const testGrapeMindsKey = () => api("/api/me/grapeminds/test", { method: "POST" });
export const wineReference = (household, name, producer, vintage) => api(withQuery("/api/cellar/grapeminds/reference", { household, name, producer, vintage }));
export const searchWine = (household, producer, name) => api("/api/cellar/grapeminds/search", { method: "POST", body: { household_id: household, producer, name } });
export const fetchWine = (household, producer, name, wineId, vintage) => api(withQuery("/api/cellar/grapeminds/fetch", { vintage }), { method: "POST", body: { household_id: household, producer, name, wine_id: wineId } });
export const fetchWinePeriod = (household, producer, name, vintage) => api(withQuery("/api/cellar/grapeminds/period", { vintage }), { method: "POST", body: { household_id: household, producer, name } });
export const applyWine = (id, fields, day) => api(withQuery(`/api/cellar/items/${id}/grapeminds`, { day }), { method: "POST", body: { fields } });

// --- Lecture des étiquettes
// Service d'IA de la personne (lecture des étiquettes) : la clé n'est jamais renvoyée.
export const getAiService = () => api("/api/me/ai");
export const saveAiService = (body) => api("/api/me/ai", { method: "PUT", body });
export const testAiService = () => api("/api/me/ai/test", { method: "POST" });
// Modèle de la maison (serveur Ollama), réglé par l'administrateur.
export const getHouseModel = () => api("/api/admin/house-model");
export const getSecrets = () => api("/api/admin/secrets");
export const getPreparations = () => api("/api/admin/preparations");
export const applyPreparations = (ids) => api("/api/admin/preparations", { method: "POST", body: { ids } });
export const saveOidcSecret = (secret) => api("/api/admin/secrets/oidc", { method: "PUT", body: { secret } });
export const saveHouseModel = (body) => api("/api/admin/house-model", { method: "PUT", body });
export const testHouseModel = () => api("/api/admin/house-model/test", { method: "POST" });

// --- Notifications (liste, réglages, appareils qui reçoivent le résumé du jour)
export const getNotifications = () => api("/api/notifications");
export const notificationCount = () => api("/api/notifications/count");
export const readNotifications = (ids) => api("/api/notifications/read", { method: "POST", body: ids ? { ids } : {} });
export const getNotificationSettings = () => api("/api/notifications/settings");
export const saveNotificationSettings = (body) => api("/api/notifications/settings", { method: "PUT", body });
export const addPushDevice = (subscription) => api("/api/notifications/devices", { method: "POST", body: subscription });
export const removePushDevice = (endpoint) => api("/api/notifications/devices/remove", { method: "POST", body: { endpoint } });
export const testPush = () => api("/api/notifications/test", { method: "POST" });

// --- Planning des repas (commun au foyer)
export const getPlanning = (params = {}) => api(withQuery("/api/planning", params));
export const getPlanningShopping = (params = {}) => api(withQuery("/api/planning/shopping", params));
export const getPlanningIdeas = (day) => api(withQuery("/api/planning/ideas", { day }));
export const getPlanningSettings = () => api("/api/planning/settings");
export const savePlanningSettings = (moments) => api("/api/planning/settings", { method: "PUT", body: { moments } });
export const addMeal = (body) => api("/api/planning/meals", { method: "POST", body });
export const updateMeal = (id, changes) => api(`/api/planning/meals/${id}`, { method: "PATCH", body: changes });
export const moveMeal = (id, day, moment) => api(`/api/planning/meals/${id}/move`, { method: "POST", body: { day, moment } });
export const deleteMeal = (id) => api(`/api/planning/meals/${id}`, { method: "DELETE" });
export const markMealCooked = (id, day) => api(`/api/planning/meals/${id}/cooked`, { method: "POST", body: { day } });
export const unmarkMealCooked = (id) => api(`/api/planning/meals/${id}/cooked`, { method: "DELETE" });

// --- Repas partagés : inviter, même sans compte, et voir qui vient. « day » : le jour de l'appareil.
export const getSharedMeals = (day) => api(withQuery("/api/meals", { day }));
export const getSharedMeal = (id, day) => api(withQuery(`/api/meals/${id}`, { day }));
export const createSharedMeal = (body, day) => api(withQuery("/api/meals", { day }), { method: "POST", body });
export const updateSharedMeal = (id, changes, day) => api(withQuery(`/api/meals/${id}`, { day }), { method: "PATCH", body: changes });
export const deleteSharedMeal = (id) => api(`/api/meals/${id}`, { method: "DELETE" });
export const getMealAccounts = (id) => api(`/api/meals/${id}/accounts`);
export const addMealGuest = (id, userId, day) => api(withQuery(`/api/meals/${id}/guests`, { day }), { method: "POST", body: { user_id: userId } });
export const removeMealGuest = (id, userId, day) => api(withQuery(`/api/meals/${id}/guests/${userId}`, { day }), { method: "DELETE" });
export const answerMeal = (id, answer, day) => api(withQuery(`/api/meals/${id}/response`, { day }), { method: "PUT", body: answer });
export const withdrawMealAnswer = (id, day) => api(withQuery(`/api/meals/${id}/response`, { day }), { method: "DELETE" });
export const removeMealResponse = (id, responseId, day) => api(withQuery(`/api/meals/${id}/responses/${responseId}`, { day }), { method: "DELETE" });
export const addMealContribution = (id, values, day) => api(withQuery(`/api/meals/${id}/contributions`, { day }), { method: "POST", body: values });
export const updateMealContribution = (id, contributionId, values, day) =>
  api(withQuery(`/api/meals/${id}/contributions/${contributionId}`, { day }), { method: "PATCH", body: values });
export const removeMealContribution = (id, contributionId, day) => api(withQuery(`/api/meals/${id}/contributions/${contributionId}`, { day }), { method: "DELETE" });
export const getMealShopping = (id) => api(`/api/meals/${id}/shopping`);

// Liens publics : partager une recette, une bouteille ou une invitation par un lien, sans compte.
export const findLink = (kind, objectId) => api(`/api/links/find?kind=${kind}&object_id=${objectId}`);
export const createLink = (kind, objectId) => api("/api/links", { method: "POST", body: { kind, object_id: objectId } });
export const deleteLink = (id) => api(`/api/links/${id}`, { method: "DELETE" });
export const getLinks = () => api("/api/links");
export const getLinksSetting = () => api("/api/admin/public-links");
export const saveLinksSetting = (enabled) => api("/api/admin/public-links", { method: "PUT", body: { enabled } });
export const getLocalHosts = () => api("/api/admin/local-hosts");
export const saveLocalHosts = (hosts) => api("/api/admin/local-hosts", { method: "PUT", body: { hosts } });
export const getBrowserName = () => api("/api/admin/browser-name");
export const saveBrowserName = (userAgent) => api("/api/admin/browser-name", { method: "PUT", body: { user_agent: userAgent } });
export const getAuditLog = (before = null) => api(`/api/admin/audit${before ? `?before=${before}` : ""}`);

// --- Traduction du contenu (recettes et fiches de la cave, français ↔ anglais)
export const translateRecipe = (id, lang) => api(`/api/recipes/${id}/translation`, { method: "POST", body: { lang }, timeout: 180000 });
export const saveRecipeTranslation = (id, lang, content) => api(`/api/recipes/${id}/translation`, { method: "PUT", body: { lang, content } });
export const translateCellarItem = (id, lang) => api(`/api/cellar/items/${id}/translation`, { method: "POST", body: { lang }, timeout: 180000 });
export const saveCellarItemTranslation = (id, lang, content) => api(`/api/cellar/items/${id}/translation`, { method: "PUT", body: { lang, content } });
export const setHouseholdAutoTranslate = (id, on) => api(`/api/households/${id}/auto-translate`, { method: "PUT", body: { on } });
export const getTranslationJob = () => api("/api/admin/translation");
export const simulateTranslation = (target) => api("/api/admin/translation/simulate", { method: "POST", body: { target } });
export const startTranslation = (target) => api("/api/admin/translation/start", { method: "POST", body: { target } });
export const stopTranslation = () => api("/api/admin/translation/stop", { method: "POST" });
