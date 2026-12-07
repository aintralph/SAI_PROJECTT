(() => {
  const form = document.getElementById("requisition-form");
  if (!form) return;

  const list = document.getElementById("line-rows");
  const template = document.getElementById("empty-line-row");
  const totalForms = form.querySelector('input[name$="-TOTAL_FORMS"]');
  if (!list || !template || !totalForms) return;

  const prefix = totalForms.name.replace(/-TOTAL_FORMS$/, "");
  const currency = form.dataset.currency || "";
  const summaryLines = form.querySelector("[data-summary-lines]");
  const summaryStandard = form.querySelector("[data-summary-standard]");
  const summaryNonStandard = form.querySelector("[data-summary-nonstandard]");
  const summaryTotal = form.querySelector("[data-summary-total]");
  const summaryUrgency = form.querySelector("[data-urgency-summary]");
  const warning = form.querySelector("[data-urgency-warning]");
  const urgencyHelp = form.querySelector("[data-urgency-help]");
  const lineCountLabel = form.querySelector("[data-line-count-label]");
  const checkLines = form.querySelector('[data-check="lines"]');
  const checkValid = form.querySelector('[data-check="valid"]');
  const specAiUrl = form.dataset.specAiUrl || "";
  const justificationAiUrl = form.dataset.justificationAiUrl || "";
  const justification = form.querySelector('[name="justification"]');
  const justificationField = form.querySelector("[data-justification-field]");
  const justificationStatus = form.querySelector(
    "[data-justification-ai-status]",
  );
  const csrfToken =
    form.querySelector('input[name="csrfmiddlewaretoken"]')?.value || "";

  const format = (value) => {
    const number = Number(value);
    if (!Number.isFinite(number)) return "0.00";
    return number.toLocaleString("en-PH", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  };

  const allRows = () => Array.from(list.querySelectorAll("[data-line-form]"));
  const visibleRows = () => allRows().filter((row) => !row.hidden);
  const rowField = (row, name) => row.querySelector(`[name$="-${name}"]`);

  const escapedPrefix = prefix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const indexPattern = new RegExp(`(${escapedPrefix})-(?:\\d+|__prefix__)-`, "g");

  const reindexRow = (row, index) => {
    row.querySelectorAll("[name], [id], [for]").forEach((element) => {
      ["name", "id", "for"].forEach((attribute) => {
        const value = element.getAttribute(attribute);
        if (value && value.includes(`${prefix}-`)) {
          element.setAttribute(attribute, value.replace(indexPattern, `$1-${index}-`));
        }
      });
    });
  };

  const renumberRows = () => {
    const rows = allRows();
    rows.forEach((row, index) => reindexRow(row, index));
    totalForms.value = rows.length;
  };

  const clearRowIdentity = (row) => {
    const idInput = row.querySelector('input[name$="-id"]');
    if (idInput) idInput.value = "";
    const deleteInput = row.querySelector('input[name$="-DELETE"]');
    if (deleteInput) deleteInput.checked = false;
    row.classList.remove("line-card-error");
    row.querySelectorAll(".err, .line-errors").forEach((error) => error.remove());
    row.querySelectorAll("[aria-invalid]").forEach((input) => {
      input.removeAttribute("aria-invalid");
    });
  };

  const syncRowType = (row) => {
    const type = rowField(row, "item_type");
    if (!type) return;
    const isStandard = type.value !== "non_standard";
    const standardWrap = row.querySelector("[data-standard-field]");
    const nonStandardWrap = row.querySelector("[data-non-standard-field]");
    const material = rowField(row, "material");
    const unit = rowField(row, "unit");

    row.classList.toggle("is-standard", isStandard);
    row.classList.toggle("is-non-standard", !isStandard);
    if (standardWrap) standardWrap.hidden = !isStandard;
    if (nonStandardWrap) nonStandardWrap.hidden = isStandard;

    if (unit) {
      unit.readOnly = isStandard;
      unit.classList.toggle("input-readonly", isStandard);
    }

    if (!isStandard) return;
    if (unit) {
      const option = material && material.selectedOptions[0];
      unit.value = option && option.dataset.unit ? option.dataset.unit : "";
    }
  };

  const isUrgent = () =>
    form.querySelector('input[name="urgency"]:checked')?.value === "yes";

  const updateUrgency = () => {
    const urgent = isUrgent();
    if (warning) warning.hidden = !urgent;
    if (urgencyHelp) urgencyHelp.hidden = urgent;
    if (justificationField) justificationField.hidden = !urgent;
    if (justification) justification.disabled = !urgent;
    if (summaryUrgency) {
      summaryUrgency.textContent = urgent
        ? "Urgent — routed directly to Purchasing"
        : "Normal request";
      summaryUrgency.classList.toggle("tone-danger", urgent);
    }
  };

  const rowIsValid = (row) => {
    const quantity = Number(rowField(row, "quantity")?.value || 0);
    if (!(quantity > 0)) return false;
    const type = rowField(row, "item_type")?.value;
    if (type !== "non_standard") {
      return Boolean(rowField(row, "material")?.value);
    }
    const description = (rowField(row, "description")?.value || "").trim();
    const unit = (rowField(row, "unit")?.value || "").trim();
    return Boolean(description && unit);
  };

  const updateTotals = () => {
    const rows = visibleRows();
    let total = 0;
    let standard = 0;
    let nonStandard = 0;
    let valid = rows.length > 0;
    const canRemove = rows.length > 1;

    rows.forEach((row, index) => {
      const removeButton = row.querySelector("[data-remove-line]");
      if (removeButton) removeButton.disabled = !canRemove;

      const quantity = Number(rowField(row, "quantity")?.value || 0);
      const price = Number(rowField(row, "estimated_unit_price")?.value || 0);
      const lineTotal = quantity * price;
      total += lineTotal;

      if (rowField(row, "item_type")?.value === "non_standard") nonStandard += 1;
      else standard += 1;

      const number = row.querySelector("[data-line-number]");
      if (number) number.textContent = String(index + 1);
      if (!rowIsValid(row)) valid = false;
    });

    if (summaryLines) summaryLines.textContent = String(rows.length);
    if (summaryStandard) summaryStandard.textContent = String(standard);
    if (summaryNonStandard) summaryNonStandard.textContent = String(nonStandard);
    if (summaryTotal) {
      summaryTotal.textContent = `${currency ? `${currency} ` : ""}${format(total)}`;
    }
    if (lineCountLabel) {
      lineCountLabel.textContent = `${rows.length} line${rows.length === 1 ? "" : "s"}`;
    }
    if (checkLines) {
      checkLines.classList.toggle("ok", rows.length > 0);
      checkLines.classList.toggle("warn", rows.length === 0);
    }
    if (checkValid) {
      checkValid.classList.toggle("ok", valid);
      checkValid.classList.toggle("warn", !valid);
    }
    updateUrgency();
  };

  const addRow = (type) => {
    const source = template.content.firstElementChild;
    if (!source) return;
    const row = source.cloneNode(true);
    list.appendChild(row);
    renumberRows();
    clearRowIdentity(row);
    const typeField = rowField(row, "item_type");
    if (typeField) typeField.value = type;
    syncRowType(row);
    updateTotals();
    const focusTarget =
      type === "non_standard"
        ? rowField(row, "description")
        : rowField(row, "material");
    if (focusTarget) focusTarget.focus();
    row.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };

  const removeRow = (row) => {
    if (visibleRows().length <= 1) return;
    const idInput = rowField(row, "id");
    const deleteInput = rowField(row, "DELETE");
    if (idInput && idInput.value && deleteInput) {
      deleteInput.checked = true;
      row.hidden = true;
    } else {
      row.remove();
    }
    renumberRows();
    updateTotals();
  };

  const rowHasContent = (row) => {
    const material = rowField(row, "material")?.value || "";
    const description = (rowField(row, "description")?.value || "").trim();
    const specification = (rowField(row, "specification")?.value || "").trim();
    const quantity = Number(rowField(row, "quantity")?.value || 0);
    const price = Number(rowField(row, "estimated_unit_price")?.value || 0);
    return Boolean(
      material || description || specification || quantity > 0 || price > 0,
    );
  };

  const pruneEmptyRows = () => {
    const rows = allRows();
    const keep = rows.filter(
      (row) => (rowField(row, "id")?.value || "") !== "" || rowHasContent(row),
    );
    if (keep.length === 0) {
      const placeholder = rows[0];
      rows.slice(1).forEach((row) => row.remove());
      if (placeholder) {
        const type = rowField(placeholder, "item_type");
        if (type) type.value = "standard";
        syncRowType(placeholder);
      }
    } else {
      rows.forEach((row) => {
        if (!keep.includes(row)) row.remove();
      });
    }
    renumberRows();
  };

  const setAiStatus = (row, message, isError = false) => {
    const status = row.querySelector("[data-ai-status]");
    if (!status) return;
    status.textContent = message;
    status.hidden = !message;
    status.classList.toggle("is-error", Boolean(isError));
  };

  const draftSpecification = async (row, button) => {
    if (!specAiUrl) return;
    const specification = rowField(row, "specification");
    if (!specification) return;
    const type = rowField(row, "item_type")?.value || "standard";
    const selected = rowField(row, "material")?.selectedOptions?.[0];
    const code =
      type === "non_standard" ? "" : (selected?.dataset.code || "").trim();
    const name =
      type === "non_standard"
        ? (rowField(row, "description")?.value || "").trim()
        : (selected?.dataset.name || selected?.textContent || "").trim();
    const description = (rowField(row, "description")?.value || "").trim();

    if (!name && !description) {
      setAiStatus(row, "Choose an item or describe it first.", true);
      return;
    }

    const original = button.textContent;
    button.disabled = true;
    button.textContent = "Drafting...";
    setAiStatus(row, "", false);
    try {
      const response = await fetch(specAiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify({
          name,
          code,
          item_type: type,
          quantity: rowField(row, "quantity")?.value || "",
          unit: rowField(row, "unit")?.value || "",
          estimated_unit_price:
            rowField(row, "estimated_unit_price")?.value || "",
          description,
          current: specification.value || "",
        }),
      });
      let data = {};
      try {
        data = await response.json();
      } catch (error) {
        data = {};
      }
      if (!response.ok) {
        throw new Error(data.error || "AI drafting failed.");
      }
      specification.value = data.specification || "";
      specification.dispatchEvent(new Event("input", { bubbles: true }));
      setAiStatus(
        row,
        data.provider ? `Drafted with ${data.provider}.` : "Drafted.",
        false,
      );
    } catch (error) {
      setAiStatus(row, error.message || "AI drafting failed.", true);
    } finally {
      button.disabled = false;
      button.textContent = original;
    }
  };

  const setJustificationStatus = (message, isError = false) => {
    if (!justificationStatus) return;
    justificationStatus.textContent = message;
    justificationStatus.hidden = !message;
    justificationStatus.classList.toggle("is-error", Boolean(isError));
  };

  const collectLines = () =>
    visibleRows()
      .map((row) => {
        const type = rowField(row, "item_type")?.value;
        const selected = rowField(row, "material")?.selectedOptions?.[0];
        const code =
          type === "non_standard"
            ? ""
            : (selected?.dataset.code || "").trim();
        const name =
          type === "non_standard"
            ? (rowField(row, "description")?.value || "").trim()
            : (selected?.dataset.name || selected?.textContent || "").trim();
        return {
          item: code && name ? `${code} - ${name}` : name,
          item_code: code,
          quantity: rowField(row, "quantity")?.value || "",
          unit: (rowField(row, "unit")?.value || "").trim(),
          estimated_unit_price: (
            rowField(row, "estimated_unit_price")?.value || ""
          ).trim(),
          specification: (rowField(row, "specification")?.value || "").trim(),
        };
      })
      .filter((line) => line.item || line.specification);

  const draftJustification = async (button) => {
    if (!justificationAiUrl || !justification) return;
    const lines = collectLines();
    if (lines.length === 0) {
      setJustificationStatus(
        "Add at least one item before drafting a justification.",
        true,
      );
      return;
    }

    const original = button.textContent;
    button.disabled = true;
    button.textContent = "Refining...";
    setJustificationStatus("", false);
    try {
      const response = await fetch(justificationAiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify({
          lines,
          urgency: isUrgent() ? "yes" : "no",
          needed_by:
            form.querySelector('[name="needed_by"]')?.value || "",
          current: justification.value || "",
        }),
      });
      let data = {};
      try {
        data = await response.json();
      } catch (error) {
        data = {};
      }
      if (!response.ok) {
        throw new Error(data.error || "AI drafting failed.");
      }
      justification.value = data.justification || "";
      justification.dispatchEvent(new Event("input", { bubbles: true }));
      setJustificationStatus(
        data.provider ? `Refined with ${data.provider}.` : "Refined.",
        false,
      );
    } catch (error) {
      setJustificationStatus(error.message || "AI refinement failed.", true);
    } finally {
      button.disabled = false;
      button.textContent = original;
    }
  };

  list.addEventListener("change", (event) => {
    const row = event.target.closest("[data-line-form]");
    if (!row) return;
    if (
      event.target.matches('select[name$="-item_type"]') ||
      event.target.matches('select[name$="-material"]')
    ) {
      syncRowType(row);
    }
    updateTotals();
  });

  list.addEventListener("input", (event) => {
    const row = event.target.closest("[data-line-form]");
    if (!row) return;
    updateTotals();
  });

  list.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    const row = button.closest("[data-line-form]");
    if (!row) return;
    if (button.matches("[data-ai-spec]")) {
      event.preventDefault();
      draftSpecification(row, button);
    } else if (button.matches("[data-remove-line]")) {
      event.preventDefault();
      removeRow(row);
    }
  });

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-add-line]");
    if (!button) return;
    event.preventDefault();
    addRow(button.dataset.addLine);
  });

  form.addEventListener("click", (event) => {
    const button = event.target.closest("[data-ai-justification]");
    if (!button) return;
    event.preventDefault();
    draftJustification(button);
  });

  form.addEventListener("change", (event) => {
    if (event.target.matches('input[name="urgency"]')) updateUrgency();
  });

  form.addEventListener("submit", (event) => {
    pruneEmptyRows();
    updateTotals();
    const action = event.submitter ? event.submitter.value : "draft";
    if (
      action === "submit" &&
      isUrgent() &&
      !window.confirm(
        "This urgent request will bypass approvals and go directly to Purchasing. Continue?",
      )
    ) {
      event.preventDefault();
    }
  });

  allRows().forEach((row) => {
    const deleteInput = rowField(row, "DELETE");
    if (deleteInput && deleteInput.checked) row.hidden = true;
    syncRowType(row);
  });
  updateTotals();
})();
