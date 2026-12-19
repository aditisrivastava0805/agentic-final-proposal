// @vitest-environment jsdom
//
// The group insights panel and award cards (X1). The panel starts collapsed,
// fetches once when opened, and shows loading, error-with-retry and the
// 1-outing note. Numbers come from the API and are only formatted.

import { act, createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import AwardCard from "./components/AwardCard.jsx";
import InsightsPanel from "./components/InsightsPanel.jsx";
import { awardsNote, savingText, tipText, winnersText } from "./insights.js";
import { paymentBadge, headline } from "./settleup.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ROOMMATES = {
  outing_count: 9,
  total_spent_cents: 62974,
  people: [
    { id: 13, name: "Kai", spend_cents: 9833, outings_attended: 8, outings_fronted: 3 },
    { id: 14, name: "Lane", spend_cents: 14654, outings_attended: 8, outings_fronted: 2 },
    { id: 15, name: "Morgan", spend_cents: 15426, outings_attended: 9, outings_fronted: 1 },
  ],
  average_tip: { tenths_of_percent: 177, receipt_count: 3 },
  netting: {
    settle_ups: [
      { id: 1, created_at: "2026-09-30T19:00:00+00:00", seeded: true, outing_count: 3, separate: 11, netted: 4, saved: 7 },
    ],
    separate: 27, netted: 11, saved: 16,
  },
  awards: [
    { key: "card_down", title: "Card Down", emoji: "💳", winners: [{ id: 13, name: "Kai" }], why: "fronted 3 of 9 outings" },
    { key: "sharing_is_caring", title: "Sharing Is Caring", emoji: "🤝",
      winners: [{ id: 14, name: "Lane" }, { id: 15, name: "Morgan" }], why: "shared 8 items with others" },
    { key: "netting_hero", title: "Netting Hero", emoji: "🦸", winners: [],
      why: "netting saved 16 payments (27 → 11) across 3 settle-ups" },
  ],
};

let root;
let container;
let fetchMock;

function respond(...answers) {
  for (const [status, body] of answers) {
    fetchMock.mockResolvedValueOnce({ ok: status < 400, status, json: async () => body });
  }
}

const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const render = (el) => act(() => root.render(el));
const text = () => container.textContent;
const click = (el) => act(() => el.dispatchEvent(new MouseEvent("click", { bubbles: true })));

beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

// --- the panel (the hub's Insights tab, decision 105) ---------------------------------

const mount = (props) => act(async () => { root.render(h(InsightsPanel, props)); });

test("the panel fetches on mount and shows totals, tip and savings", async () => {
  respond([200, ROOMMATES]);
  await mount({ groupId: 4, outingCount: 9 });
  await flush();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock).toHaveBeenCalledWith("/api/groups/4/insights", expect.anything());
  expect(text()).toContain("$629.74");
  expect(text()).toContain("17.7%");
  expect(text()).toContain("27 → 11 across 1 settle-up");
  expect(text()).not.toContain("Each settle-up");   // one settle-up: the tile says it
  expect(text()).toContain("$154.26");   // Morgan's spend, formatted only
  expect(container.querySelectorAll(".award-card")).toHaveLength(3);
});

test("while loading, the panel says so", async () => {
  fetchMock.mockReturnValueOnce(new Promise(() => {}));   // never answers
  await mount({ groupId: 4, outingCount: 9 });
  expect(container.querySelector("[role=status]").textContent).toContain("Adding things up…");
});

test("people are listed by spend, highest first", async () => {
  respond([200, ROOMMATES]);
  await mount({ groupId: 4, outingCount: 9 });
  await flush();
  const names = [...container.querySelectorAll(".lines .person-name")].map((n) => n.textContent);
  expect(names).toEqual(["Morgan", "Lane", "Kai"]);
});

test("a group with one outing says awards come later", async () => {
  respond([200, { ...ROOMMATES, outing_count: 1, awards: [],
    netting: { settle_ups: [], separate: 0, netted: 0, saved: 0 } }]);
  await mount({ groupId: 4, outingCount: 1 });
  await flush();
  expect(text()).toContain("Awards appear after 2 outings.");
  expect(text()).toContain("after your first settle-up");
  expect(container.querySelectorAll(".award-card")).toHaveLength(0);
});

test("a group with no outings shows an empty state and fetches nothing", async () => {
  await mount({ groupId: 4, outingCount: 0 });
  expect(text()).toContain("Insights and awards appear once the group has outings.");
  expect(fetchMock).not.toHaveBeenCalled();
});

test("an error shows a retry that fetches again", async () => {
  respond([500, { error: "Database is busy" }], [200, ROOMMATES]);
  await mount({ groupId: 4, outingCount: 9 });
  await flush();
  expect(container.querySelector("[role=alert]").textContent).toContain("Database is busy");
  await click(container.querySelector("[role=alert] button"));
  await flush();
  expect(text()).toContain("$629.74");
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

// --- award cards --------------------------------------------------------------------

test("an award card shows co-winners in order, the why, and the accent badge", () => {
  render(h("ul", null, h(AwardCard, { award: ROOMMATES.awards[1] })));
  expect(container.querySelector(".award-title").textContent).toBe("Sharing Is Caring");
  expect(container.querySelector(".award-winners .person-name").textContent).toBe("Lane and Morgan");
  expect(container.querySelectorAll(".award-winners .avatar")).toHaveLength(2);
  expect(text()).toContain("shared 8 items with others");
  expect(container.querySelector(".award-badge").textContent).toBe("🤝");
});

test("Netting Hero goes to the whole group, with no avatars", () => {
  render(h("ul", null, h(AwardCard, { award: ROOMMATES.awards[2] })));
  expect(container.querySelector(".award-winners .person-name").textContent).toBe("The whole group");
  expect(container.querySelectorAll(".award-winners .avatar")).toHaveLength(0);
});

// --- words ----------------------------------------------------------------------------

test("tip text uses integer tenths of a percent", () => {
  expect(tipText({ tenths_of_percent: 177, receipt_count: 3 })).toBe("17.7%");
  expect(tipText({ tenths_of_percent: 200, receipt_count: 1 })).toBe("20.0%");
  expect(tipText({ tenths_of_percent: 5, receipt_count: 1 })).toBe("0.5%");
  expect(tipText(null)).toBe("No tips yet");
});

test("winners, savings and the awards note", () => {
  expect(winnersText([{ name: "Alex" }, { name: "Casey" }, { name: "Drew" }])).toBe("Alex, Casey and Drew");
  expect(winnersText([{ name: "Kai" }])).toBe("Kai");
  expect(savingText({ separate: 5, netted: 3, saved: 2 })).toBe("5 → 3 payments, saved 2");
  expect(savingText({ separate: 1, netted: 1, saved: 0 })).toBe("1 payment, nothing to net");
  expect(awardsNote(1)).toBe("Awards appear after 2 outings.");
  expect(awardsNote(2)).toBeNull();
});

test("seeded settle-ups read as samples", () => {
  expect(paymentBadge("sample")).toEqual({ label: "Sample, never sent", tone: "settled" });
  expect(headline({ seeded: true, state: "completed", payment_count: 4 })).toBe("Sample settle-up");
});

// --- phone polish 2 (decision 103) ----------------------------------------------------

const ONE_OUTING = {
  ...ROOMMATES, outing_count: 1, awards: [], average_tip: null,
  people: [{ id: 2, name: "Bob", spend_cents: 929, outings_attended: 1, outings_fronted: 0 }],
  netting: { settle_ups: [{ id: 5, created_at: "2026-12-17T20:23:00+00:00", seeded: false,
                            outing_count: 1, separate: 2, netted: 2, saved: 0 }],
             separate: 2, netted: 2, saved: 0 },
};

test("nothing saved by netting reads None yet, not 0", async () => {
  respond([200, ONE_OUTING]);
  await mount({ groupId: 4, outingCount: 1 });
  await flush();
  const tile = [...container.querySelectorAll(".stat")].find((s) => s.textContent.includes("Payments saved"));
  expect(tile.querySelector(".stat-value").textContent).toBe("None yet");
});

test("two settle-ups: each one's saving is listed, samples marked", async () => {
  const second = { id: 2, created_at: "2026-10-31T19:00:00+00:00", seeded: false,
                   outing_count: 2, separate: 5, netted: 3, saved: 2 };
  respond([200, { ...ROOMMATES, netting: { ...ROOMMATES.netting,
                                           settle_ups: [...ROOMMATES.netting.settle_ups, second] } }]);
  await mount({ groupId: 4, outingCount: 9 });
  await flush();
  expect(text()).toContain("Each settle-up");
  expect(text()).toContain("11 → 4 payments, saved 7");
  expect(text()).toContain("sample");
  expect(text()).toContain("5 → 3 payments, saved 2");
});

test("one settle-up that saved nothing: no Each settle-up section", async () => {
  respond([200, ONE_OUTING]);
  await mount({ groupId: 4, outingCount: 1 });
  await flush();
  expect(text()).not.toContain("Each settle-up");
  expect(text()).not.toContain("nothing to net");
});

test("each person's line says came to and paid for", async () => {
  respond([200, ONE_OUTING]);
  await mount({ groupId: 4, outingCount: 1 });
  await flush();
  expect(text()).toContain("came to 1 of 1 · paid for 0");
  expect(text()).not.toContain("fronted");
});
