// Accès à l'API JSON. Une réponse 401 signifie « pas connecté ».

export class ApiError extends Error {
  constructor(status, detail) {
    super(typeof detail === "string" ? detail : `Erreur ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

export async function api(path, { method = "GET", body } = {}) {
  const options = { method, headers: { Accept: "application/json" }, credentials: "same-origin" };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data?.detail);
  return data;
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

// --- Photos : le fichier est envoyé tel quel, le serveur le redimensionne.
export async function uploadPhoto(file) {
  const response = await fetch("/api/photos", {
    method: "POST",
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": file.type || "application/octet-stream" },
    body: file,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data?.detail);
  return data;
}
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
export const totpSetup = () => api("/api/me/totp/setup", { method: "POST" });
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
export const adminAccept = (id, body) => api(`/api/admin/requests/${id}/accept`, { method: "POST", body });
export const adminRefuse = (id) => api(`/api/admin/requests/${id}/refuse`, { method: "POST" });
export const adminGrantModule = (id, module, allowed) => api(`/api/admin/accounts/${id}/modules/${module}`, { method: "PUT", body: { allowed } });
export const getAbout = () => api("/api/about");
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
export const getStockLocations = (household) => api(`/api/stock/locations?household=${household}`);
export const addStockLocation = (household, name) => api("/api/stock/locations", { method: "POST", body: { household_id: household, name } });
export const renameStockLocation = (id, name) => api(`/api/stock/locations/${id}`, { method: "PATCH", body: { name } });
export const deleteStockLocation = (id) => api(`/api/stock/locations/${id}`, { method: "DELETE" });
export const lookupBarcode = (code, household) => api(withQuery(`/api/stock/barcode/${encodeURIComponent(code)}`, { household }));
export const previewQuickStock = (household, text) => api("/api/stock/quick/preview", { method: "POST", body: { household_id: household, text } });
export const addQuickStock = (household, items, day) => api(withQuery("/api/stock/quick", { day }), { method: "POST", body: { household_id: household, items } });
export const getRecipeStock = (id, params = {}) => api(withQuery(`/api/stock/recipe/${id}`, params));
export const rememberIngredient = (household, ingredient, productId) => api("/api/stock/links", { method: "PUT", body: { household_id: household, ingredient, product_id: productId } });
export const forgetIngredient = (household, ingredient) => api(withQuery("/api/stock/links", { household, ingredient }), { method: "DELETE" });
export const deductStock = (household, items) => api("/api/stock/deduct", { method: "POST", body: { household_id: household, items } });
export const createHousehold = (name) => api("/api/households", { method: "POST", body: { name } });

// --- Listo (liaison par compte ; les jetons restent sur le serveur)
export const getListo = () => api("/api/listo");
export const saveListoUrl = (url) => api("/api/listo/url", { method: "PUT", body: { url } });
export const connectListo = () => api("/api/listo/connect", { method: "POST" });
export const disconnectListo = () => api("/api/listo/disconnect", { method: "POST" });
export const resumeListo = () => api("/api/listo/resume", { method: "POST" });
export const listoLists = (names) => api("/api/listo/lists", { method: "POST", body: { names } });
export const listoSend = (items) => api("/api/listo/send", { method: "POST", body: { items } });
