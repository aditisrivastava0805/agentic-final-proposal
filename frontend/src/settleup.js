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
    case "sample": return { label: "Sample, never sent", tone: "settled" };
    default: return { label: status, tone: "pending" };
  }
}

/** The status page's headline for a settle-up's state. */
export function headline(view) {
  if (view.seeded) return "Sample settle-up";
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

/** How an outing's settle-up status reads (decisions 81, 87). "Settled" in
 *  the API means its requests were all delivered; the money itself moves
 *  outside the app, so the words stop at "sent". */
export function outingStatusBadge(status) {
  if (status === "settling") return { label: "Sending requests", tone: "pending" };
  if (status === "settled") return { label: "Requests sent", tone: "settled" };
  return null;
}

/** A group with nothing open, after its settle-ups finished (decision 87).
 *  requestsSent: payment requests those settle-ups sent. With none, nobody
 *  owed anyone, so "All square" is true; otherwise people have only been asked. */
export function nothingOpenWords(requestsSent) {
  if (requestsSent === 0) {
    return { title: "All square", text: "Every outing evened out. Nobody needed to pay anyone." };
  }
  return {
    title: "Everyone's been asked",
    text: "Waiting on payments: paying happens outside the app.",
  };
}

/** The badge beside a person on a locked outing (decision 88): "requested" only
 *  for people who were sent a request in the settle-up, since it nets every
 *  outing in it. Others (like the person who's owed) get no badge. */
export function lockedPersonBadge(personId, settleUp, settled) {
  if (!settleUp?.requested_person_ids.includes(personId)) return null;
  return settled ? { label: "requested", tone: "settled" } : { label: "sending", tone: "pending" };
}

/** Celebrate (decision 94) only when this page saw the settle-up unfinished
 *  (sending, or stopped and then resumed) and now sees it completed with
 *  requests sent; not when opening one that had already finished. A runner
 *  can finish between two polls, so "interrupted" straight to "completed"
 *  counts too. Arriving from Approve counts as having seen it sending. */
export function justFinished(previousState, view) {
  return (previousState === "sending" || previousState === "interrupted")
    && view?.state === "completed" && view.payment_count > 0;
}
