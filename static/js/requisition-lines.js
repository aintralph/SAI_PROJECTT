(() => {
  const form = document.getElementById("requisition-form");
  if (!form) return;

  const list = document.getElementById("line-rows");
  const template = document.getElementById("empty-line-row");
  const totalForms = form.querySelector('input[name$="-TOTAL_FORMS"]');
  if (!list || !template || !totalForms) return;

  const prefix = totalForms.name.replace(/-TOTAL_FORMS$/, "");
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
  const justificationButton = form.querySelector("[data-ai-justification]");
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

  const updateSpecificationButton = (row) => {
    const button = row.querySelector("[data-ai-spec]");
    if (!button || button.disabled) return;
    button.textContent = rowField(row, "specification")?.value.trim()
      ? "Refine with AI"
      : "Draft with AI";
  };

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
        ? "Urgent priority · ODM approval required"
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
      updateSpecificationButton(row);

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
      summaryTotal.textContent = `₱${format(total)}`;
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
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    row.scrollIntoView({ block: "nearest", behavior: reduceMotion ? "auto" : "smooth" });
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
    status.classList.toggle("is-error", Boolean(isError));
  };

  const lineContext = (row) => {
    const type = rowField(row, "item_type")?.value;
    const material = rowField(row, "material");
    const materialId = type !== "non_standard" ? material?.value || "" : "";
    const selected = materialId ? material.selectedOptions[0] : null;
    const description = type === "non_standard"
      ? rowField(row, "description")?.value.trim() || ""
      : "";
    const code = selected?.dataset.code || "";
    const name = selected?.dataset.name || description;
    return {
      item_type: type,
      material_id: materialId,
      item: code && name ? `${code} - ${name}` : name,
      name,
      code,
      description,
      quantity: rowField(row, "quantity")?.value || "",
      unit: rowField(row, "unit")?.value.trim() || "",
    };
  };

  const draftSpecification = async (row, button) => {
    if (!specAiUrl) return;
    const specification = rowField(row, "specification");
    if (!specification) return;
    const current = specification.value;
    const refining = Boolean(current.trim());
    const context = lineContext(row);
    button.disabled = true;
    button.textContent = refining ? "Refining..." : "Drafting...";
    setAiStatus(row, "");
    try {
      const response = await fetch(specAiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify({ current, ...context }),
      });
      const data = await response.json().catch(() => ({}));
      if (
        !response.ok ||
        typeof data.specification !== "string" ||
        !data.specification.trim()
      ) {
        throw new Error(data.error || "The AI could not update the specification.");
      }
      if (!row.isConnected || row.hidden) return;
      if (
        specification.value !== current ||
        JSON.stringify(lineContext(row)) !== JSON.stringify(context)
      ) {
        setAiStatus(
          row,
          "The line changed while AI was working. Run it again to use your latest input.",
        );
        return;
      }
      specification.value = data.specification;
      specification.dispatchEvent(new Event("input", { bubbles: true }));
      setAiStatus(
        row,
        refining
          ? "Specification refined. Review before submitting."
          : "Draft added. Fill in any placeholders.",
      );
    } catch (error) {
      setAiStatus(row, error.message || "The AI could not update the specification.", true);
    } finally {
      button.disabled = false;
      updateSpecificationButton(row);
    }
  };

  const setJustificationStatus = (message, isError = false) => {
    if (!justificationStatus) return;
    justificationStatus.textContent = message;
    justificationStatus.classList.toggle("is-error", Boolean(isError));
  };

  const updateJustificationButton = () => {
    if (!justificationButton || justificationButton.disabled) return;
    justificationButton.textContent = justification?.value.trim()
      ? "Refine with AI"
      : "Draft with AI";
  };

  const collectLines = () =>
    visibleRows()
      .map((row) => ({
        ...lineContext(row),
        specification: rowField(row, "specification")?.value.trim() || "",
      }))
      .filter((line) => line.item || line.material_id || line.specification || line.quantity)
      .slice(0, 25);

  const draftJustification = async (button) => {
    if (!justificationAiUrl || !justification) return;
    const current = justification.value;
    const refining = Boolean(current.trim());
    const lines = collectLines();
    const neededBy = form.querySelector('[name="needed_by"]')?.value || "";
    const payload = { current, lines, urgency: "yes", needed_by: neededBy };
    button.disabled = true;
    button.textContent = refining ? "Refining..." : "Drafting...";
    setJustificationStatus("");
    try {
      const response = await fetch(justificationAiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify(payload),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || typeof data.justification !== "string" || !data.justification.trim()) {
        throw new Error(data.error || "AI could not update the justification.");
      }
      if (
        !isUrgent() ||
        justification.value !== current ||
        JSON.stringify(collectLines()) !== JSON.stringify(lines) ||
        (form.querySelector('[name="needed_by"]')?.value || "") !== neededBy
      ) {
        setJustificationStatus("The request changed while AI was working. Run it again to use your latest input.");
        return;
      }
      justification.value = data.justification;
      justification.dispatchEvent(new Event("input", { bubbles: true }));
      setJustificationStatus(
        refining ? "Justification refined. Review before submitting." : "Draft added. Fill in any placeholders.",
      );
    } catch (error) {
      setJustificationStatus(error.message || "AI could not update the justification.", true);
    } finally {
      button.disabled = false;
      updateJustificationButton();
    }
  };

  justification?.addEventListener("input", updateJustificationButton);
  updateJustificationButton();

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
        "Submit this requisition to ODM for urgent review? ODM approval is required before sourcing.",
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
