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
