// "Viewing as" (decisions 48, 77): which person the app shows balances for.
// Remembered in the browser. It is not authentication: anyone can pick anyone.
//
// Storage can be missing or throw (private windows, blocked site data), so
// every read and write is guarded; a failed read just means "ask again".

import { formatCents } from "./money.js";

export const VIEWER_KEY = "billSplitter.viewerId";

function defaultStorage() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

/** The remembered person id, or null. */
export function readViewerId(storage = defaultStorage()) {
  try {
    const raw = storage?.getItem(VIEWER_KEY);
    if (typeof raw !== "string" || !/^[1-9][0-9]*$/.test(raw)) return null;
    return Number(raw);
  } catch {
    return null;
  }
}

/** Remember a person id (null forgets it). Returns false if storage refused. */
export function writeViewerId(id, storage = defaultStorage()) {
  try {
    if (!storage) return false;
    if (id === null) storage.removeItem(VIEWER_KEY);
    else storage.setItem(VIEWER_KEY, String(id));
    return true;
  } catch {
    return false;
  }
}

/** Is the viewer one of these members? Only members can change a group
 *  (decision 104); everyone else sees it read-only. */
export function isMember(members, viewerId) {
  return viewerId !== null && (members ?? []).some((m) => m.id === viewerId);
}

export const NOT_MEMBER_NOTE =
  "You're not in this group — switch Viewing as to a member to make changes.";

/** A balance from the API in words. Pass you=true for the viewer; otherwise the
 *  words follow the person's name ("Drew" + "owes $9.22"). Formatting only. */
export function balanceWords(cents, you = false) {
  if (cents === 0) return "All square";
  const amount = formatCents(Math.abs(cents));
  if (cents > 0) return you ? `you're owed ${amount}` : `is owed ${amount}`;
  return you ? `you owe ${amount}` : `owes ${amount}`;
}

/** "Blair pays Alex", "You pay Alex", "Blair pays you". The amount is shown beside it. */
export function paymentWords(payment, viewerId) {
  const payerIsYou = payment.payer.id === viewerId;
  const payer = payerIsYou ? "You" : payment.payer.name;
  const payee = payment.payee.id === viewerId ? "you" : payment.payee.name;
  return `${payer} ${payerIsYou ? "pay" : "pays"} ${payee}`;
}
