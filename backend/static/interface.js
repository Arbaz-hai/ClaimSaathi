(() => {
  const hi = document.documentElement.lang === "hi";
  const menu = document.querySelector("#menu");
  document
    .querySelector("[data-copy]")
    ?.addEventListener("click", async (event) => {
      const button = event.currentTarget;
      const code = button.previousElementSibling;
      try {
        await navigator.clipboard.writeText(code.textContent);
        button.textContent = hi ? "कॉपी हो गया" : "Copied";
      } catch {
        window.getSelection().selectAllChildren(code);
        button.textContent = hi ? "चयन कॉपी करें" : "Copy selection";
      }
    });
  menu.addEventListener("click", () => {
    const open = menu.getAttribute("aria-expanded") === "true";
    menu.setAttribute("aria-expanded", String(!open));
    document.querySelector("#main-nav").classList.toggle("open", !open);
  });

  document.querySelector("#main-nav").addEventListener("click", () => {
    if (menu.getAttribute("aria-expanded") === "true") menu.click();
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
  if (uploadField) {
    const form = uploadField.form;
    const output = form.querySelector("output");
    const send = form.querySelector("button");
    const link = form.querySelector("#sample-preview");
    const status = form.querySelector(".file-check");
    let revision = 0;
    async function preview() {
      const current = ++revision;
      if (link.href.startsWith("blob:")) URL.revokeObjectURL(link.href);
      link.hidden = true;
      status.textContent = "";
      const file = uploadField.files[0];
      const invalid =
        file &&
        (!/\.(pdf|txt)$/i.test(file.name) || !file.size || file.size > 65536);
      const error = invalid
        ? hi
          ? "64 KiB तक की PDF या TXT चुनें।"
          : "Choose a nonempty PDF or TXT up to 64 KiB."
        : "";
      uploadField.setCustomValidity(error);
      output.textContent =
        error || (file ? file.name + " · " + file.size + " B" : "");
      send.disabled = !file || !!error;
      if (send.disabled || !/\.pdf$/i.test(file.name)) return;
      // Compare locally and link only to the trusted sample. Never embed an arbitrary PDF.
      try {
        const sample = await fetch("/workspace/sample", { cache: "no-store" });
        if (!sample.ok) return;
        const known = new Uint8Array(await sample.arrayBuffer());
        const chosen = new Uint8Array(await file.arrayBuffer());
        if (revision !== current) return;
        const matches =
          known.length === chosen.length &&
          chosen.every((v, i) => v === known[i]);
        if (matches)
          link.href = URL.createObjectURL(
            new Blob([known], { type: "application/pdf" }),
          );
        link.hidden = !matches;
        status.textContent = matches
          ? hi
            ? "नमूना मिला।"
            : "Matches this case’s sample PDF."
          : hi
            ? "यह पीडीएफ नमूने से अलग है। केवल काल्पनिक फ़ाइल भेजें।"
            : "This PDF differs from the sample. Send fictional files only.";
      } catch {
        if (revision === current)
          status.textContent = hi
            ? "पूर्वावलोकन उपलब्ध नहीं है।"
            : "Preview unavailable.";
      }
    }
    uploadField.addEventListener("change", preview);
    form.addEventListener("submit", () => {
      form.querySelector("progress").hidden = false;
      send.disabled = true;
    });
    window.addEventListener("pageshow", () => {
      form.querySelector("progress").hidden = true;
      preview();
    });
  }
  document.querySelectorAll('form[action*="/review/"]').forEach((form) => {
    form.addEventListener("submit", (event) => {
      const reason = form
        .querySelector(":checked")
        ?.parentElement.textContent.trim();
      const question =
        reason ||
        (hi ? "मैंने रिकॉर्ड जाँच लिए हैं।" : "I have checked the claim records.");
      if (
        !window.confirm(question + " " + event.submitter.innerText.trim() + "?")
      )
        event.preventDefault();
    });
  });
  document.querySelector(".composer")?.addEventListener("submit", () => {
    document.querySelector("#voice-status").textContent = hi
      ? "जवाब जाँच रहे हैं…"
      : "Checking your answer…";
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
      status.textContent = !query
        ? ""
        : count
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
    let lastOpened;
    for (const topic of topics) {
      topic.addEventListener("toggle", () => {
        if (topic.open && !input.value.trim()) lastOpened = topic;
      });
    }
    language.addEventListener("click", () => {
      const active =
        lastOpened?.open && !lastOpened.hidden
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
    const order = document.querySelector("#order");
    const pager = document.querySelector(".pager");
    const prev = document.querySelector("#prev");
    const next = document.querySelector("#next");
    let page = 0;
    const size = 6;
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
        if (!item.hidden) item.hidden = Math.floor(count++ / size) !== page;
      }
      pager.hidden = count <= size;
      prev.disabled = page === 0;
      next.disabled = (page + 1) * size >= count;
      pager.querySelector("output").textContent =
        page + 1 + " / " + Math.ceil(count / size);
      for (const button of filters)
        button.setAttribute(
          "aria-pressed",
          String(button.dataset.filter === filter),
        );
      document.querySelector("#empty").hidden = count > 0;
    }
    prev.onclick = () => {
      page--;
      applyFilters();
    };
    next.onclick = () => {
      page++;
      applyFilters();
    };
    function resetPage() {
      page = 0;
      applyFilters();
    }
    order.onchange = () => {
      const rows = [...queue.children];
      rows.sort((a, b) =>
        order.value === "name"
          ? a.textContent.localeCompare(b.textContent)
          : order.value === "bill"
            ? b.dataset.bill - a.dataset.bill
            : b.dataset.updated.localeCompare(a.dataset.updated),
      );
      queue.append(...rows);
      resetPage();
    };
    search.addEventListener("input", resetPage);
    filters.forEach((button) =>
      button.addEventListener("click", () => {
        filter = button.dataset.filter;
        sessionStorage.setItem(key, filter);
        resetPage();
      }),
    );
    order.onchange();
  }
})();
