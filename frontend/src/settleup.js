// Words and choices for settle-up screens (W3). No money here: amounts come
// from the API and are only formatted by <Money>.

import { newKey } from "./key.js";

/** A payment's status from the API (decision 54) as a badge: label and style.
 *  "unconfirmed" means the runner stopped mid-request (window B or C): the
 *  request may or may not have arrived, and Resume settles it with the same
 *  token. It uses the failed style but doesn't claim the request failed. */
export function paymentBadge(status) {
  switch (status) {
    case "pending": return { label: "Pending", tone: "pending" };
    case "sending": return { label: "Sending", tone: "sending" };
    case "delivered": return { label: "✓ Delivered", tone: "delivered" };
    case "unconfirmed": return { label: "Not confirmed", tone: "failed" };
    default: return { label: status, tone: "pending" };
  }
}

/** The status page's headline for a settle-up's state. */
export function headline(view) {
  if (view.state === "completed") {
    return view.payment_count === 0
      ? "All square: nobody needed to pay anyone."
      : "Everyone's been asked!";
  }
  if (view.state === "sending") return "Sending requests…";
  return "Sending stopped";
}

/** Keep polling the status while the runner is sending. */
export function shouldPoll(view) {
  return view?.state === "sending";
}

/** The client_key for an Approve body (decision 51). The same body keeps its
 *  key, so a double-click or a retried request reuses it; a different body
 *  (the outings were reloaded, the demo crash changed) gets a fresh key, so
 *  it is never refused as "key reused for a different settle-up". */
export function keyForBody(previous, body, make = newKey) {
  const text = JSON.stringify(body);
  if (previous && previous.body === text) return previous;
  return { body: text, key: make() };
}

/** How an outing's settle-up status reads (decision 81). */
export function outingStatusBadge(status) {
  if (status === "settling") return { label: "Being settled", tone: "pending" };
  if (status === "settled") return { label: "Settled", tone: "settled" };
  return null;
}
