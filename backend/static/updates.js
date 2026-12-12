const updates = document.currentScript.dataset;
async function checkForUpdates() {
  try {
    const result = await fetch(updates.source, {method: updates.method, cache: "no-store"});
    if (result.status === 401) { location.reload(); return; }
    if (result.ok && String((await result.json())[updates.field]) !== updates.version) {
      location.reload();
      return;
    }
  } catch { /* Retry after a temporary local connection failure. */ }
  setTimeout(checkForUpdates, 2500);
}
setTimeout(checkForUpdates, 2500);
