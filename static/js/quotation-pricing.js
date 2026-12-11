(() => {
  const form = document.querySelector("#quotation-form");
  if (!form) return;

  const items = [...form.querySelectorAll("[data-quote-quantity]")].map((row) => ({
    quantity: scaledDecimal(row.dataset.quoteQuantity),
    input: row.querySelector('[name^="unit_price_"]'),
    total: row.querySelector("[data-quote-line-total]"),
  }));
  if (items.length === 0) return;

  const currency = form.elements.namedItem("currency");
  const total = form.querySelector("[data-quote-total]");
  const progress = form.querySelector("[data-quote-progress]");
  const scale = 10_000n;

  // Read the decimal exactly at the same four-place precision as the stored price.
  function scaledDecimal(value) {
    const match = /^(-?)(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?$/i.exec(value);
    if (!match) return null;
    const [, sign, whole, fraction = "", exponent = "0"] = match;
    const digits = whole + fraction;
    const shift = 4 - fraction.length + Number(exponent);
    if (!digits || !Number.isInteger(shift) || shift < 0 || shift > 18) return null;
    const amount = BigInt(digits) * 10n ** BigInt(shift);
    if (amount >= 10n ** 18n) return null;
    return sign ? -amount : amount;
  }

  function formatTotal(product, code) {
    const sign = product < 0n ? "-" : "";
    const absolute = product < 0n ? -product : product;
    const rounded = (absolute + scale / 2n) / scale;
    const whole = (rounded / scale).toLocaleString("en-PH");
    const fraction = (rounded % scale).toString().padStart(4, "0").replace(/0+$/, "");
    const amount = whole + (fraction ? "." + fraction : "");
    const prefix = code === "PHP" ? "₱" : code + " ";
    return code ? sign + prefix + amount : sign + amount;
  }

  function updateTotals() {
    const code = currency.value.trim().toUpperCase();
    let sum = 0n;
    let priced = 0;
    for (const item of items) {
      const price = scaledDecimal(item.input.value);
      if (price === null || price < 0n || item.quantity === null) {
        item.total.textContent = "—";
        continue;
      }
      const product = item.quantity * price;
      item.total.textContent = formatTotal(product, code);
      sum += product;
      priced += 1;
    }

    total.textContent = priced === items.length ? formatTotal(sum, code) : "—";
    const message = priced === items.length ? "" : `${priced} of ${items.length} priced`;
    if (progress.textContent !== message) progress.textContent = message;
  }

  currency.addEventListener("input", updateTotals);
  items.forEach((item) => item.input.addEventListener("input", updateTotals));
  updateTotals();
  form.querySelectorAll("[data-quote-preview]").forEach((element) => {
    element.hidden = false;
  });
})();
