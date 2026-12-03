// Money in the browser: typed dollars -> integer cents, and integer cents ->
// display text. Only string operations, never float math (decision 60).
// Every total, share and balance comes from the API (split.py).

const MAX_DIGITS = 15; // stays well inside Number.MAX_SAFE_INTEGER

/** "12.50", "$1,234.5", "-5", ".99" -> integer cents, or null if it isn't money. */
export function parseDollars(text) {
  let s = String(text ?? "").trim().replace(/^−/, "-");
  let negative = false;
  if (s.startsWith("-")) {
    negative = true;
    s = s.slice(1).trim();
  }
  if (s.startsWith("$")) s = s.slice(1).trim();
  const match = /^(\d{1,3}(?:,\d{3})+|\d*)(?:\.(\d{0,2}))?$/.exec(s);
  if (!match) return null;
  const whole = match[1].replace(/,/g, "");
  const fraction = match[2] ?? "";
  if (whole === "" && fraction === "") return null; // "", ".", "$"
  const digits = (whole + fraction.padEnd(2, "0")).replace(/^0+(?=\d)/, "");
  if (digits.length > MAX_DIGITS) return null;
  const cents = parseInt(digits, 10);
  return negative && cents !== 0 ? -cents : cents;
}

function checkCents(cents) {
  if (!Number.isInteger(cents)) throw new Error(`not integer cents: ${cents}`);
}

function wholeAndFraction(cents) {
  const digits = String(Math.abs(cents)).padStart(3, "0");
  return [digits.slice(0, -2), digits.slice(-2)];
}

/** 123456 -> "$1,234.56"; -500 -> "−$5.00" (a real minus sign). */
export function formatCents(cents) {
  checkCents(cents);
  const [whole, fraction] = wholeAndFraction(cents);
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${cents < 0 ? "−" : ""}$${grouped}.${fraction}`;
}

/** Cents -> text for an input box that parseDollars reads back: -500 -> "-5.00". */
export function centsToInput(cents) {
  checkCents(cents);
  const [whole, fraction] = wholeAndFraction(cents);
  return `${cents < 0 ? "-" : ""}${whole}.${fraction}`;
}
