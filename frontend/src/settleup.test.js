import { describe, expect, test } from "vitest";
import {
  headline, justFinished, keyForBody, lockedPersonBadge, nothingOpenWords, outingStatusBadge, paymentBadge, shouldPoll,
} from "./settleup.js";

describe("paymentBadge", () => {
  test("each API status has its own label and style", () => {
    expect(paymentBadge("pending")).toEqual({ label: "Pending", tone: "pending" });
    expect(paymentBadge("sending")).toEqual({ label: "Sending", tone: "sending" });
    expect(paymentBadge("delivered")).toEqual({ label: "✓ Delivered", tone: "delivered" });
  });

  test("an unconfirmed request looks failed but doesn't say it failed", () => {
    const badge = paymentBadge("unconfirmed");
    expect(badge.tone).toBe("failed");
    expect(badge.label).toBe("Not confirmed");
  });
});

describe("headline and polling", () => {
  test("by state", () => {
    expect(headline({ state: "sending", payment_count: 6 })).toBe("Sending requests…");
    expect(headline({ state: "interrupted", payment_count: 6 })).toBe("Sending stopped");
    expect(headline({ state: "completed", payment_count: 6 })).toBe("Everyone's been asked!");
    expect(headline({ state: "completed", payment_count: 0 })).toMatch(/All square/);
  });

  test("polls only while sending", () => {
    expect(shouldPoll({ state: "sending" })).toBe(true);
    expect(shouldPoll({ state: "interrupted" })).toBe(false);
    expect(shouldPoll({ state: "completed" })).toBe(false);
    expect(shouldPoll(null)).toBe(false);
  });
});

describe("keyForBody", () => {
  let n = 0;
  const make = () => `key-${++n}`;

  test("the same body keeps its key, so a double-click reuses it", () => {
    const first = keyForBody(null, { outing_ids: [1, 2] }, make);
    const again = keyForBody(first, { outing_ids: [1, 2] }, make);
    expect(again.key).toBe(first.key);
  });

  test("a different body gets a new key", () => {
    const first = keyForBody(null, { outing_ids: [1, 2] }, make);
    const changed = keyForBody(first, { outing_ids: [1, 2], crash_on_step: 3 }, make);
    expect(changed.key).not.toBe(first.key);
  });
});

test("outingStatusBadge", () => {
  expect(outingStatusBadge("open")).toBeNull();
  expect(outingStatusBadge("settling")).toEqual({ label: "Sending requests", tone: "pending" });
  expect(outingStatusBadge("settled")).toEqual({ label: "Requests sent", tone: "settled" });
});

describe("nothingOpenWords (decision 87)", () => {
  test("after requests went out it never says All square", () => {
    const words = nothingOpenWords(6);
    expect(words.title).toBe("Everyone's been asked");
    expect(words.text).toMatch(/Waiting on payments/);
    expect(JSON.stringify(words)).not.toMatch(/All square/);
  });
  test("only zero-payment settle-ups are All square", () => {
    expect(nothingOpenWords(0).title).toBe("All square");
  });
});

describe("lockedPersonBadge (decision 88)", () => {
  const settleUp = { id: 1, requested_person_ids: [2, 5] };
  test("people sent a request read requested, or sending while it sends", () => {
    expect(lockedPersonBadge(2, settleUp, true)).toEqual({ label: "requested", tone: "settled" });
    expect(lockedPersonBadge(5, settleUp, false)).toEqual({ label: "sending", tone: "pending" });
  });
  test("people who weren't asked (the one who's owed) get no badge", () => {
    expect(lockedPersonBadge(1, settleUp, true)).toBeNull();
    expect(lockedPersonBadge(1, null, true)).toBeNull();
  });
});

describe("justFinished (decision 94)", () => {
  const done = { state: "completed", payment_count: 6 };
  test("celebrates when this page saw sending finish", () => {
    expect(justFinished("sending", done)).toBe(true);
  });
  test("not when opening a settle-up that had already finished", () => {
    expect(justFinished(undefined, done)).toBe(false);
    expect(justFinished("completed", done)).toBe(false);
  });
  test("a Resume that finishes between two polls still celebrates", () => {
    expect(justFinished("interrupted", done)).toBe(true);
  });
  test("not after a stop, and not when nobody was asked", () => {
    expect(justFinished("sending", { state: "interrupted", payment_count: 6 })).toBe(false);
    expect(justFinished("sending", { state: "completed", payment_count: 0 })).toBe(false);
  });
});
