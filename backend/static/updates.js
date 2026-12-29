(() => {
  const updates = document.currentScript.dataset;
  const indicator = document.querySelector("[data-live]");
  const originalLabel = indicator?.textContent;
  let busy = false;
  async function checkForUpdates() {
    if (busy || document.hidden) return;
    busy = true;
    try {
      const result = await fetch(updates.source, {
        cache: "no-store",
        signal: AbortSignal.timeout(8000),
      });
      if (result.status === 401) {
        location.replace(location.pathname);
        return;
      }
      if (!result.ok) throw Error("Offline");
      const data = await result.json();
      if (String(data[updates.field]) !== updates.version) {
        if (
          document.querySelector("dialog[open]") ||
          document.querySelector("#find-case:focus")
        ) {
          if (indicator)
            indicator.textContent =
              document.documentElement.lang === "hi" ? "नई सूचना" : "New update";
          return;
        }
        const url = new URL(location.href);
        url.searchParams.delete("listen");
        if (url.pathname.startsWith("/workspace/staff/")) {
          url.pathname = "/workspace/staff/desk";
          const selected = document.querySelector(".queue-item[aria-current]");
          if (selected)
            url.searchParams.set(
              "packet",
              new URL(selected.href).searchParams.get("packet"),
            );
        } else if (
          url.pathname.startsWith("/patient/") &&
          !["/patient/documents", "/patient/desk"].includes(url.pathname)
        )
          url.pathname = "/patient/desk";
        // Replacing an identical URL ending in #case only scrolls the old DOM.
        if (url.href === location.href) location.reload();
        else location.replace(url);
        return;
      }
      if (indicator) indicator.textContent = originalLabel;
    } catch {
      if (indicator)
        indicator.textContent =
          document.documentElement.lang === "hi"
            ? "फिर जुड़ रहा है…"
            : "Reconnecting…";
    } finally {
      busy = false;
    }
  }
  setInterval(checkForUpdates, 2500);
  document.addEventListener("visibilitychange", checkForUpdates);
})();
