(() => {
  const settings = document.querySelector('meta[name="sai-writing-url"]');
  if (!settings?.content) return;

  const admin = settings.hasAttribute("data-admin");
  const textarea = admin ? "textarea.vLargeTextField" : "textarea";
  const selectors = [
    `form ${textarea}:not([data-ai-writing-custom])`,
    'form input[type="text"][data-ai-writing]',
  ];
  if (admin) {
    for (const field of ["notes", "warranty", "payment_terms"]) {
      selectors.push(`form input.vTextField:is([name="${field}"], [name$="-${field}"])`);
    }
  }
  const selector = selectors.join(", ");
  const enhanced = new WeakSet();

  function controlValue(control, field) {
    if (
      !control?.value || control === field || control.disabled ||
      control.type === "hidden" || control.parentElement?.closest("[hidden]") ||
      (control.type === "number" && !control.validity.valid)
    ) return "";

    if (control instanceof HTMLSelectElement) {
      return control.selectedOptions[0]?.textContent.trim() || "";
    }
    const value = control.value.trim();
    if (control.type === "number" && /^-?\d+\.\d+$/.test(value)) {
      return value.replace(/0+$/, "").replace(/\.$/, "");
    }
    return value;
  }

  function writingContext(field) {
    const context = {};
    const form = field.form;
    if (form.hasAttribute("data-ai-inspection")) {
      const lineId = field.closest("[data-inspection-rejection]")?.dataset.inspectionRejection;
      const lines = Array.from(form.querySelectorAll("[data-inspection-line]"))
        .map((row) => row.dataset.inspectionLine)
        .filter((id) => !lineId || id === lineId)
        .map((id) => ({
          id,
          accepted: form.elements.namedItem(`accepted_${id}`).value,
          rejected: form.elements.namedItem(`rejected_${id}`).value,
          reason: controlValue(form.elements.namedItem(`reason_${id}`), field),
          notes: controlValue(form.elements.namedItem(`notes_${id}`), field),
        }));
      return { line_id: lineId || null, lines };
    }
    const row = field.closest("[data-line-form], .quotation-item, tr, .inline-related");
    const rowControls = row ? Array.from(row.querySelectorAll("input, select, textarea")) : [];
    const page = document.querySelector("#main h1, #content h1")?.textContent.trim();
    if (page) context.page = page;
    for (const name of [
      "material", "supplier", "warehouse", "requisition", "purchase_order",
      "delivery", "rfq", "quotation", "quotation_total", "replenishment", "adjustment",
      "adjustment_reason",
      "invoice_number", "quantity_invoiced", "quantity", "quantity_delta", "received",
      "unit", "specification", "needed_by", "valid_until", "lead_time_days",
    ]) {
      const local = rowControls.find((control) => {
        if (control.form !== form) return false;
        const localName = control.name.replace(/^.*-\d+-/, "").replace(/_\d+$/, "");
        return localName === name;
      });
      const attribute = "data-ai-context-" + name.replace(/_/g, "-");
      const known = field.closest(`[${attribute}]`)?.getAttribute(attribute).trim();
      const value = controlValue(local, field) || known ||
        controlValue(form.elements.namedItem(name), field);
      // New delivery rows start at zero until the receiver enters a quantity.
      if (value && !(name === "received" && Number(value) === 0)) context[name] = value;
    }

    if (admin && document.body.matches(".app-catalog.model-material")) {
      const name = controlValue(form.elements.namedItem("name"), field);
      const code = controlValue(form.elements.namedItem("code"), field);
      const material = [code, name].filter(Boolean).join(" - ");
      if (material) context.material = material;
    }
    if (admin && document.body.matches(".app-catalog.model-supplier")) {
      const supplier = controlValue(form.elements.namedItem("name"), field);
      if (supplier) context.supplier = supplier;
    }
    return context;
  }

  function attach(field) {
    if (
      enhanced.has(field) || field.disabled || field.readOnly || field.hidden ||
      field.closest(".empty-form")
    ) return;
    const csrf = field.form?.elements.namedItem("csrfmiddlewaretoken");
    if (!csrf) return;
    enhanced.add(field);

    const label = field.labels?.[0];
    const subject =
      field.dataset.aiWriting || label?.textContent.trim() || field.name.replace(/[_-]/g, " ");
    const tools = document.createElement("div");
    const button = document.createElement("button");
    const status = document.createElement("span");
    tools.className = "ai-writing-tools";
    button.className = "ai-writing-button";
    button.type = "button";
    status.className = "ai-writing-status";
    status.setAttribute("role", "status");
    tools.append(button, status);
    (label?.contains(field) ? label : field).after(tools);

    const updateButton = () => {
      if (button.disabled) return;
      const action = field.value.trim() ? "Refine with AI" : "Draft with AI";
      button.textContent = action;
      if (subject) button.setAttribute("aria-label", `${action} for ${subject}`);
    };
    const setStatus = (message, isError = false) => {
      status.textContent = message;
      status.classList.toggle("is-error", isError);
    };
    field.addEventListener("input", updateButton);
    updateButton();

    button.addEventListener("click", async () => {
      if (!field.form || field.matches(":disabled") || field.readOnly || field.closest("[hidden]")) return;
      const current = field.value;
      const refining = Boolean(current.trim());
      const maxLength = field.maxLength;
      const context = writingContext(field);
      button.disabled = true;
      button.textContent = refining ? "Refining…" : "Drafting…";
      setStatus("");

      try {
        const response = await fetch(field.form.dataset.aiWritingUrl || settings.content, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrf.value },
          body: JSON.stringify({ current, field: subject, max_length: maxLength, context }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || typeof data.text !== "string" || !data.text.trim()) {
          setStatus(data.error || "AI writing assistance is unavailable right now.", true);
        } else if (
          !field.isConnected || !field.form || field.value !== current || field.disabled ||
          field.readOnly || field.closest("[hidden]") ||
          JSON.stringify(writingContext(field)) !== JSON.stringify(context)
        ) {
          setStatus("This field changed while AI was working. Run it again to use your latest text.");
        } else if (maxLength >= 0 && data.text.length > maxLength) {
          setStatus("The suggestion is too long for this field. Your text is still here.", true);
        } else {
          field.value = field instanceof HTMLInputElement
            ? data.text.replace(/\s*\r?\n\s*/g, " ")
            : data.text;
          field.dispatchEvent(new Event("input", { bubbles: true }));
          setStatus(refining ? "Text refined. Review before saving." : "Draft added. Fill in any placeholders.");
        }
      } catch {
        setStatus("AI writing assistance is unavailable right now.", true);
      } finally {
        button.disabled = false;
        updateButton();
      }
    });
  }

  document.querySelectorAll(selector).forEach(attach);
  // Requisition and admin inline forms can add editable rows after the page loads.
  const observer = new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) {
        if (!(node instanceof Element)) continue;
        if (node.matches(selector)) attach(node);
        node.querySelectorAll(selector).forEach(attach);
      }
    }
  });
  observer.observe(document.body, { childList: true, subtree: true });
})();
