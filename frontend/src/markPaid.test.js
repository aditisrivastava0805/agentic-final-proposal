// S-A: mark as paid (decisions 106-112). Words and choices only; the counts
// come from the API. The hub titles are the owner's, from
// tests/fixtures/groups/group_two_outings_paid.json.

import { describe, expect, test } from "vitest";
import {
  allSquareKey, canMarkPaid, groupAllSquare, justAllSquare, lockedPersonBadge, paymentBadge,
  paymentsWords,
} from "./settleup.js";

const ALEX = 1, DREW = 4, GRAY = 7;
const drewToAlex = { payer: { id: DREW, name: "Drew" }, payee: { id: ALEX, name: "Alex" } };

function hub(paid, { sent = 6, open = 0, unfinished = null } = {}) {
  return {
    unsettled_outing_count: open, unfinished_settle_up: unfinished,
    requests_sent_count: sent, paid_count: paid,
    settle_ups: [{ id: 3, state: "completed", seeded: false }, { id: 1, state: "completed", seeded: true }],
  };
}

describe("paymentsWords", () => {
  test("the owner's fixture: 4 of 6 paid, then All square", () => {
    expect(paymentsWords(6, 4).title).toBe("Waiting on payments · 4 of 6 paid");
    expect(paymentsWords(6, 6).title).toBe("All square");
  });
  test("a zero-payment settle-up stays All square with its own words", () => {
    expect(paymentsWords(0, 0).title).toBe("All square");
    expect(paymentsWords(0, 0).text).toMatch(/Nobody needed to pay/);
  });
  test("none paid yet", () => {
    expect(paymentsWords(6, 0).title).toBe("Waiting on payments · 0 of 6 paid");
  });
});

describe("canMarkPaid (decision 108)", () => {
  test("the payer or the payee, nobody else", () => {
    expect(canMarkPaid(drewToAlex, DREW)).toBe(true);
    expect(canMarkPaid(drewToAlex, ALEX)).toBe(true);
    expect(canMarkPaid(drewToAlex, GRAY)).toBe(false);
    expect(canMarkPaid(drewToAlex, null)).toBe(false);
  });
});

describe("badges", () => {
  test("a paid request", () => {
    expect(paymentBadge("paid")).toEqual({ label: "✓ Paid", tone: "delivered" });
  });
  test("an outing's person whose requests are all paid (decision 112)", () => {
    const settleUp = { id: 1, requested_person_ids: [2, 5], paid_person_ids: [2] };
    expect(lockedPersonBadge(2, settleUp, true)).toEqual({ label: "paid", tone: "delivered" });
    expect(lockedPersonBadge(5, settleUp, true)).toEqual({ label: "requested", tone: "settled" });
  });
});

describe("All square and its confetti, once", () => {
  test("all square needs nothing open, nothing sending, everything paid", () => {
    expect(groupAllSquare(hub(6))).toBe(true);
    expect(groupAllSquare(hub(5))).toBe(false);
    expect(groupAllSquare(hub(6, { open: 1 }))).toBe(false);
    expect(groupAllSquare(hub(6, { unfinished: { id: 4 } }))).toBe(false);
  });
  test("fires on the last mark seen on this page", () => {
    expect(justAllSquare(hub(5), hub(6))).toBe(true);
  });
  test("never on a first load, a re-render, or an unmark", () => {
    expect(justAllSquare(null, hub(6))).toBe(false);
    expect(justAllSquare(hub(6), hub(6))).toBe(false);
    expect(justAllSquare(hub(6), hub(5))).toBe(false);
  });
  test("not for a zero-payment settle-up (that celebrates on its status page)", () => {
    expect(justAllSquare(hub(0, { sent: 0, open: 1 }), hub(0, { sent: 0 }))).toBe(false);
  });
  test("remembered by the newest live settle-up", () => {
    expect(allSquareKey(hub(6))).toBe("paid:3");
  });
});
