(() => {
  document.querySelectorAll("[data-line-form]").forEach((card) => {
    const type = card.querySelector('select[name$="-item_type"]');
    if (!type) return;
    const standardFields = card.querySelectorAll("[data-standard-field]");
    const nonStandardFields = card.querySelectorAll("[data-non-standard-field]");
    const nonStandardNote = card.querySelector("[data-non-standard-note]");

    const sync = () => {
      const isStandard = type.value === "standard";
      card.classList.toggle("is-standard", isStandard);
      card.classList.toggle("is-non-standard", !isStandard);
      standardFields.forEach((field) => {
        field.hidden = !isStandard;
      });
      nonStandardFields.forEach((field) => {
        field.hidden = isStandard;
      });
      if (nonStandardNote) nonStandardNote.hidden = isStandard;
    };

    type.addEventListener("change", sync);
    sync();
  });
})();
