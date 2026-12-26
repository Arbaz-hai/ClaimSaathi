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
  const help = document.querySelector(".help-search");
  if (help) {
    const input = help.querySelector("input");
    const status = help.querySelector('[role="status"]');
    const topics = [...document.querySelectorAll(".faq details")];
    const language = document.querySelector(".language");
    let previous;
    function filterTopics() {
      const query = input.value.trim().normalize().toLowerCase();
      if (query && !previous) previous = topics.filter((topic) => topic.open);
      const words = query.split(/\s+/);
      let count = 0;
      for (const topic of topics) {
        const text = topic.textContent.normalize().toLowerCase();
        topic.hidden = !words.every((word) => text.includes(word));
        if (!topic.hidden) count++;
        if (query) topic.open = !topic.hidden;
        else if (previous) topic.open = previous.includes(topic);
      }
      if (!query) previous = null;
      status.textContent = !query ? "" : count
        ? `${status.dataset.count} · ${count}`
        : status.dataset.none;
    }
    function openHelp() {
      const target = topics.find((topic) => "#" + topic.id === location.hash);
      language.hash = target ? location.hash : "";
      if (!target) return;
      input.value = "";
      filterTopics();
      for (const topic of topics) topic.open = topic === target;
      target.scrollIntoView();
    }
    help.hidden = false;
    input.addEventListener("input", filterTopics);
    window.addEventListener("hashchange", openHelp);
    // Repeating a fragment link does not fire hashchange after filtering.
    document.querySelector('footer a[href="/help#privacy"]')?.addEventListener("click", (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      if (location.hash === event.currentTarget.hash) openHelp();
    });
    let lastOpened;
    for (const topic of topics) {
      topic.addEventListener("toggle", () => {
        if (topic.open && !input.value.trim()) lastOpened = topic;
      });
    }
    language.addEventListener("click", () => {
      const active = lastOpened?.open && !lastOpened.hidden
        ? lastOpened
        : topics.find((topic) => topic.open && !topic.hidden);
      language.hash = active?.id || "";
    });
    openHelp();
  }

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
