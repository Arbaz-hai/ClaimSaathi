(() => {
  const menu = document.querySelector("#menu");
  document
    .querySelector("[data-copy]")
    ?.addEventListener("click", async (event) => {
      const button = event.currentTarget;
      const code = button.previousElementSibling;
      try {
        await navigator.clipboard.writeText(code.textContent);
        button.textContent = "Copied";
      } catch {
        window.getSelection().selectAllChildren(code);
        button.textContent = "Copy selection";
      }
    });
  menu.addEventListener("click", () => {
    const open = menu.getAttribute("aria-expanded") === "true";
    menu.setAttribute("aria-expanded", String(!open));
    document.querySelector("#main-nav").classList.toggle("open", !open);
  });

  document
    .querySelectorAll("[data-print]")
    .forEach((button) =>
      button.addEventListener("click", () => window.print()),
    );
  document.querySelectorAll("[data-dialog]").forEach((button) =>
    button.addEventListener("click", () => {
      document.getElementById(button.dataset.dialog).showModal();
    }),
  );
  document
    .querySelectorAll("[data-close]")
    .forEach((button) =>
      button.addEventListener("click", () => button.closest("dialog").close()),
    );
  const uploadField = document.querySelector("#identity-upload");
  uploadField?.addEventListener("change", () => {
    if (uploadField.files.length) uploadField.form.requestSubmit();
  });
  function openHelp() {
    const target = document.getElementById(location.hash.slice(1));
    if (target?.tagName === "DETAILS") target.open = true;
  }
  openHelp();
  window.addEventListener("hashchange", openHelp);

  const search = document.querySelector("#find-case");
  if (search) {
    const queue = document.querySelector(".queue");
    const filters = document.querySelectorAll("[data-filter]");
    const key = "inbox-" + queue.dataset.role;
    let filter = sessionStorage.getItem(key) || "all";
    function applyFilters() {
      const query = search.value.trim().toLowerCase();
      let count = 0;
      for (const item of queue.children) {
        const matches =
          filter === "all" ||
          item.dataset.state ===
            (filter === "ready" ? queue.dataset.role : filter);
        item.hidden =
          !matches || !item.textContent.toLowerCase().includes(query);
        if (!item.hidden) count++;
      }
      for (const button of filters)
        button.setAttribute(
          "aria-pressed",
          String(button.dataset.filter === filter),
        );
      document.querySelector("#empty").hidden = count > 0;
    }
    search.addEventListener("input", applyFilters);
    filters.forEach((button) =>
      button.addEventListener("click", () => {
        filter = button.dataset.filter;
        sessionStorage.setItem(key, filter);
        applyFilters();
      }),
    );
    applyFilters();
  }
})();
