(() => {
  const root = document.getElementById("correspondence-app");
  if (!root) return;

  const urls = {
    draft: root.dataset.draftUrl,
    review: root.dataset.reviewUrl,
    refine: root.dataset.refineUrl,
    approve: root.dataset.approveUrl,
    send: root.dataset.sendUrl,
    feedback: root.dataset.feedbackUrl,
    detailTemplate: root.dataset.detailUrlTemplate,
  };

  const state = {
    id: root.dataset.correspondenceId || "",
    generationId: root.dataset.generationId || "",
  };

  const $ = (id) => document.getElementById(id);

  function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return parts.pop().split(";").shift();
    return "";
  }

  function setBusy(button, busy, label) {
    if (!button) return;
    if (busy) {
      button.dataset.originalLabel = button.textContent;
      button.disabled = true;
      button.textContent = label || "Working…";
    } else {
      button.disabled = false;
      button.textContent = button.dataset.originalLabel || button.textContent;
    }
  }

  async function post(url, payload) {
    const response = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken"),
        "X-Requested-With": "XMLHttpRequest",
      },
      body: JSON.stringify(payload),
    });
    let data = {};
    try {
      data = await response.json();
    } catch (error) {
      data = { error: "The server returned an invalid response." };
    }
    if (!response.ok) {
      throw new Error(data.error || `Request failed (${response.status}).`);
    }
    return data;
  }

  function setStatus(label) {
    const badge = $("preview-status");
    if (badge) badge.textContent = label || "Draft";
  }

  function showIssues(review) {
    const container = $("preview-issues");
    if (!container) return;
    container.replaceChildren();
    if (!review) return;
    const issues = review.issues || [];
    if (!issues.length) return;
    const list = document.createElement("ul");
    list.className = "mini plain";
    issues.forEach((issue) => {
      const item = document.createElement("li");
      const body = document.createElement("span");
      body.className = "t";
      const title = document.createElement("b");
      title.textContent = issue.severity || "info";
      const text = document.createElement("span");
      text.textContent = issue.message || String(issue);
      body.append(title, text);
      item.append(body);
      list.append(item);
    });
    container.append(list);
  }

  function enableActions(enabled) {
    ["btn-review", "btn-approve", "btn-send", "btn-refine", "btn-feedback-accept", "btn-feedback-reject"].forEach(
      (id) => {
        const button = $(id);
        if (button) button.disabled = !enabled;
      },
    );
    const open = $("btn-open");
    if (open) open.disabled = !enabled;
  }

  function render(data) {
    state.id = data.id || state.id;
    state.generationId = data.generation_id || state.generationId || "";
    const subject = $("preview-subject");
    const body = $("preview-body");
    if (subject) subject.value = data.subject || "";
    if (body) body.value = data.body || "";
    setStatus(data.status_label || data.status || "Draft");
    showIssues(data.review);
    enableActions(Boolean(state.id));
    const open = $("btn-open");
    if (open && state.id && urls.detailTemplate) {
      open.dataset.href = urls.detailTemplate.replace(
        "00000000-0000-0000-0000-000000000000",
        state.id,
      );
    }
  }

  function showError(error) {
    const container = $("preview-issues");
    if (!container) return;
    container.replaceChildren();
    const alert = document.createElement("div");
    alert.className = "alert alert-error";
    alert.textContent = error.message || String(error);
    container.append(alert);
  }

  const form = $("compose-form");
  if (form) {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = $("btn-draft");
      setBusy(button, true, "Drafting…");
      try {
        const entityType = $("entity_type").value;
        const factsRaw = $("facts") ? $("facts").value.trim() : "";
        let facts = {};
        if (entityType === "general" && factsRaw) {
          try {
            facts = JSON.parse(factsRaw);
          } catch (error) {
            throw new Error("Facts must be valid JSON.");
          }
        }
        const payload = {
          entity_type: entityType,
          entity_id: entityType === "requisition" ? $("entity_id").value : "general",
          template_key: $("template_key").value,
          tone: $("tone").value,
          channel: $("channel").value,
          supplier_id: $("supplier_id").value || null,
          recipient_name: $("recipient_name").value,
          recipient_email: $("recipient_email").value,
          note: $("note").value,
          facts,
          action: $("template_key").value.replace("requisition_", ""),
        };
        const data = await post(urls.draft, payload);
        render(data);
      } catch (error) {
        showError(error);
      } finally {
        setBusy(button, false);
      }
    });
  }

  async function action(buttonId, url, payload, busyLabel) {
    const button = $(buttonId);
    setBusy(button, true, busyLabel);
    try {
      const data = await post(url, { correspondence_id: state.id, ...payload });
      render(data);
      return data;
    } catch (error) {
      showError(error);
    } finally {
      setBusy(button, false);
    }
  }

  const reviewButton = $("btn-review");
  if (reviewButton) {
    reviewButton.addEventListener("click", () => {
      if (!state.id) return;
      action("btn-review", urls.review, {}, "Reviewing…");
    });
  }

  const approveButton = $("btn-approve");
  if (approveButton) {
    approveButton.addEventListener("click", () => {
      if (!state.id) return;
      action("btn-approve", urls.approve, {}, "Approving…");
    });
  }

  const sendButton = $("btn-send");
  if (sendButton) {
    sendButton.addEventListener("click", () => {
      if (!state.id) return;
      action("btn-send", urls.send, {}, "Sending…");
    });
  }

  const refineButton = $("btn-refine");
  if (refineButton) {
    refineButton.addEventListener("click", () => {
      if (!state.id) return;
      const instruction = $("refine-instruction").value.trim();
      if (!instruction) {
        showError(new Error("Enter a refinement instruction first."));
        return;
      }
      action("btn-refine", urls.refine, { instruction }, "Refining…");
    });
  }

  const openButton = $("btn-open");
  if (openButton) {
    openButton.addEventListener("click", () => {
      if (openButton.dataset.href) window.location.href = openButton.dataset.href;
    });
  }

  async function feedback(accepted) {
    if (!state.generationId) {
      showError(new Error("No AI generation is available for feedback."));
      return;
    }
    const button = accepted ? $("btn-feedback-accept") : $("btn-feedback-reject");
    setBusy(button, true, "Saving…");
    try {
      await post(urls.feedback, {
        generation_id: state.generationId,
        accepted,
      });
      const container = $("preview-issues");
      if (container) {
        container.replaceChildren();
        const note = document.createElement("p");
        note.className = "hint";
        note.textContent = accepted
          ? "Feedback recorded: draft accepted."
          : "Feedback recorded: draft rejected.";
        container.append(note);
      }
    } catch (error) {
      showError(error);
    } finally {
      setBusy(button, false);
    }
  }

  const acceptButton = $("btn-feedback-accept");
  if (acceptButton) acceptButton.addEventListener("click", () => feedback(true));
  const rejectButton = $("btn-feedback-reject");
  if (rejectButton) rejectButton.addEventListener("click", () => feedback(false));

  enableActions(Boolean(state.id));
})();
