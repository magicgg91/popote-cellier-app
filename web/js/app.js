import { loadMessages, t, translatePage } from "./i18n.js";

async function start() {
  await loadMessages(document.documentElement.lang || "fr");
  translatePage();
  const status = document.getElementById("status");
  try {
    const response = await fetch("/api/health");
    const data = await response.json();
    status.textContent = t("health.ok", { version: data.version });
  } catch {
    status.textContent = t("health.error");
  }
}

start();
