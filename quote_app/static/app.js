"use strict";

// Limits mirror the backend (quote_app/schemas.py). The backend is the authority;
// these checks only give the user faster feedback.
const MAX_LOAN_AMOUNT = 100000000;
const MAX_TERM_MONTHS = 480;
const RISK_BANDS = ["LOW", "MEDIUM", "HIGH"];
// Longer than the backend's worst case (3 vendor attempts of 5 s plus pauses).
const REQUEST_TIMEOUT_MS = 20000;

const form = document.getElementById("quote-form");
const button = document.getElementById("submit-button");
const loading = document.getElementById("loading");
const errorBox = document.getElementById("error");
const result = document.getElementById("result");
const FIELDS = ["loanAmount", "loanTermInMonths", "riskBand"];

const currency = new Intl.NumberFormat("en-AU", { style: "currency", currency: "AUD" });
const percent = new Intl.NumberFormat("en-AU", { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Check the raw form values. Returns { values, errors }. */
function validate(raw) {
  const errors = {};
  const values = {};

  const amountText = raw.loanAmount.trim().replace(/,/g, "");
  if (!/^\d+(\.\d{1,2})?$/.test(amountText)) {
    errors.loanAmount = "Enter an amount in dollars, with at most two decimal places.";
  } else {
    values.loanAmount = Number(amountText);
    if (values.loanAmount <= 0) errors.loanAmount = "The amount must be greater than zero.";
    else if (values.loanAmount > MAX_LOAN_AMOUNT) errors.loanAmount = "The amount is above the maximum of $100,000,000.";
  }

  const termText = raw.loanTermInMonths.trim();
  if (!/^\d+$/.test(termText)) {
    errors.loanTermInMonths = "Enter a whole number of months.";
  } else {
    values.loanTermInMonths = Number(termText);
    if (values.loanTermInMonths < 1 || values.loanTermInMonths > MAX_TERM_MONTHS) {
      errors.loanTermInMonths = `The term must be between 1 and ${MAX_TERM_MONTHS} months.`;
    }
  }

  if (!RISK_BANDS.includes(raw.riskBand)) errors.riskBand = "Select a risk band.";
  else values.riskBand = raw.riskBand;

  return { values, errors };
}

function showFieldErrors(errors) {
  for (const name of FIELDS) {
    const input = document.getElementById(name);
    const message = errors[name] || "";
    // textContent, never innerHTML: nothing from the user or the server is run as HTML.
    document.getElementById(`${name}-error`).textContent = message;
    if (message) input.setAttribute("aria-invalid", "true");
    else input.removeAttribute("aria-invalid");
  }
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = false;
}

function showQuote(quote) {
  document.getElementById("result-quoteId").textContent = quote.quoteId;
  document.getElementById("result-commissionRate").textContent = percent.format(quote.commissionRate);
  document.getElementById("result-totalCommission").textContent = currency.format(quote.totalCommission);
  result.hidden = false;
}

function setLoading(isLoading) {
  button.disabled = isLoading;
  button.setAttribute("aria-busy", String(isLoading));
  loading.hidden = !isLoading;
}

/** Call the backend. Resolves to the quote, or throws an Error whose message is safe to show. */
async function requestQuote(values) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  let response;
  try {
    response = await fetch("/api/quotes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
      signal: controller.signal,
    });
  } catch (cause) {
    const error = new Error(
      cause.name === "AbortError"
        ? "The request took too long. Please try again."
        : "Could not reach the server. Check your connection and try again."
    );
    throw error;
  } finally {
    clearTimeout(timer);
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    // Not JSON (for example a proxy error page); handled below.
  }

  if (!response.ok) {
    const error = new Error((body && body.error && body.error.message) || "Something went wrong. Please try again.");
    error.fields = (body && body.error && body.error.fields) || null;
    throw error;
  }
  if (!body || typeof body.quoteId !== "string") {
    throw new Error("The server returned an unexpected response. Please try again.");
  }
  return body;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (button.disabled) return; // a request is already in flight

  errorBox.hidden = true;
  result.hidden = true;

  const raw = Object.fromEntries(new FormData(form));
  const { values, errors } = validate(raw);
  showFieldErrors(errors);
  const firstInvalid = FIELDS.find((name) => errors[name]);
  if (firstInvalid) {
    document.getElementById(firstInvalid).focus();
    return;
  }

  setLoading(true);
  try {
    showQuote(await requestQuote(values));
  } catch (error) {
    if (error.fields) showFieldErrors(error.fields);
    showError(error.message);
  } finally {
    setLoading(false);
  }
});
