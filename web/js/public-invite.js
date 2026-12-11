// Page d'invitation publique (/p/…) : « Mon lien » copie le lien personnel.
// Sans script, ou sans presse-papiers, le lien s'ouvre simplement (à garder en favori).
for (const link of document.querySelectorAll("[data-copy]")) {
  link.addEventListener("click", async (event) => {
    if (!navigator.clipboard) return;
    event.preventDefault();
    try {
      await navigator.clipboard.writeText(link.href);
      link.querySelector("span").textContent = link.dataset.copied;
    } catch {
      location.href = link.href;
    }
  });
}
