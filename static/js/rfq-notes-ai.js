(() => {
  const form = document.querySelector("#new-rfq-form");
  if (!form) return;

  const notes = form.elements.namedItem("notes");
  const dueAt = form.elements.namedItem("due_at");
  const button = form.querySelector("[data-rfq-notes-ai]");
  const status = form.querySelector("[data-rfq-notes-ai-status]");
  const csrfToken = form.elements.namedItem("csrfmiddlewaretoken").value;
  const failureMessage = "AI drafting failed. You can still edit the notes.";

  const setStatus = (message, isError = false) => {
    status.textContent = message;
    status.classList.toggle("is-error", isError);
  };

  const updateButton = () => {
    if (!button.disabled) {
      button.textContent = notes.value.trim() ? "Refine with AI" : "Draft with AI";
    }
  };

  notes.addEventListener("input", updateButton);
  updateButton();
  button.addEventListener("click", async () => {
    const current = notes.value;
    const deadline = dueAt?.value || "";
    const refining = Boolean(current.trim());
    button.disabled = true;
    button.textContent = refining ? "Refining…" : "Drafting…";
    setStatus("");

    try {
      const response = await fetch(form.dataset.notesAiUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
        body: JSON.stringify({
          current,
          requisition: form.dataset.requisitionId || "",
          due_at: deadline,
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || typeof data.notes !== "string" || !data.notes.trim()) {
        setStatus(data.error || failureMessage, true);
      } else if (notes.value !== current || (dueAt?.value || "") !== deadline) {
        setStatus(
          "The form changed while AI was working. Run it again to use your latest details.",
        );
      } else {
        notes.value = data.notes;
        setStatus(
          refining ? "Notes refined. Review before issuing." : "Draft added. Fill in any placeholders.",
        );
      }
    } catch {
      setStatus(failureMessage, true);
    } finally {
      button.disabled = false;
      updateButton();
    }
  });
})();
