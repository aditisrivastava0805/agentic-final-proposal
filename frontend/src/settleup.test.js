import { describe, expect, test } from "vitest";
import { headline, keyForBody, outingStatusBadge, paymentBadge, shouldPoll } from "./settleup.js";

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
  expect(outingStatusBadge("settling")).toEqual({ label: "Being settled", tone: "pending" });
  expect(outingStatusBadge("settled")).toEqual({ label: "Settled", tone: "settled" });
});
