(() => {
  const results = document.getElementById("history-results");
  const errorMessage = document.getElementById("history-page-error");
  let activeRequest;

  async function loadPage(url, updateUrl) {
    activeRequest?.abort();
    const controller = new AbortController();
    activeRequest = controller;
    results.setAttribute("aria-busy", "true");
    errorMessage.hidden = true;
    let focusTarget;

    try {
      const response = await fetch(url, {
        headers: { "X-Requested-With": "XMLHttpRequest" },
        redirect: "error",
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("History request failed");

      const fragment = document.createElement("template");
      fragment.innerHTML = await response.text();
      const nextResults = fragment.content.querySelector("#history-results");
      if (!nextResults) throw new Error("History results missing");
      if (controller.signal.aborted) return;

      const focusDirection = document.activeElement?.dataset.historyPage;
      if (updateUrl && url !== window.location.href) window.history.pushState(null, "", url);
      results.replaceChildren(...nextResults.childNodes);

      if (focusDirection) {
        focusTarget = results.querySelector(`[data-history-page="${focusDirection}"]`)
          || results.querySelector("[data-history-page-number]") || results;
      }
    } catch {
      if (!controller.signal.aborted) errorMessage.hidden = false;
    } finally {
      if (activeRequest === controller) {
        activeRequest = null;
        results.removeAttribute("aria-busy");
      }
    }
    focusTarget?.focus({ preventScroll: true });
  }

  results.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey
        || event.shiftKey || event.altKey) return;
    const link = event.target.closest("a[data-history-page]");
    if (!link) return;

    event.preventDefault();
    loadPage(link.href, true);
  });

  window.addEventListener("popstate", () => loadPage(window.location.href, false));
})();
