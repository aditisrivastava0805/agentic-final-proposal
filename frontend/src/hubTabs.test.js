// @vitest-environment jsdom
//
// The group hub's tabs (decision 105): Outings by default, History and
// Insights by ?tab=, kept in the URL so refresh and back/forward keep them.
// Accessible tabs: aria-selected, aria-controls, a roving tabIndex, and
// ←/→/Home/End. Insights fetches only the first time its tab opens.

import { act, createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ViewerProvider } from "./components/Viewer.jsx";
import { HUB_TABS, nextTabIndex, searchForTab, tabFromSearch } from "./hubTabs.js";
import GroupHub from "./pages/GroupHub.jsx";
import { VIEWER_KEY } from "./viewer.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const KAI = { id: 13, name: "Kai" };
const NOOR = { id: 16, name: "Noor" };

const RESPONSES = {
  "/api/people": [KAI, NOOR],
  "/api/groups/4": {
    id: 4, name: "Roommates", members: [KAI, NOOR],
    outings: [
      { id: 1, title: "Move-in pizza", date: "2026-09-05", total_cents: 6000, status: "settled" },
      { id: 9, title: "Friendsgiving groceries", date: "2026-11-28", total_cents: 8500, status: "open" },
    ],
  },
  "/api/groups/4/balances": {
    group: { id: 4, name: "Roommates" },
    unsettled_outing_count: 1,
    people: [
      { ...KAI, share_cents: 1900, paid_cents: 0, balance_cents: -1900 },
      { ...NOOR, share_cents: 1400, paid_cents: 3300, balance_cents: 1900 },
    ],
    payments: [{ payer: KAI, payee: NOOR, amount_cents: 1900 }],
    payments_if_settled_separately_count: 1,
    unfinished_settle_up: null,
    settle_ups: [{ id: 1, created_at: "2026-09-30T19:00:00+00:00", completed_at: "2026-09-30T19:00:05+00:00",
                   payment_count: 4, state: "completed", seeded: true }],
  },
  "/api/groups/4/insights": {
    outing_count: 2, total_spent_cents: 14500, people: [], average_tip: null,
    netting: { settle_ups: [], separate: 0, netted: 0, saved: 0 }, awards: [],
  },
};

let root;
let container;
let fetchMock;
let router;

beforeEach(() => {
  fetchMock = vi.fn(async (url) => ({ ok: true, status: 200, json: async () => RESPONSES[url] }));
  vi.stubGlobal("fetch", fetchMock);
  localStorage.setItem(VIEWER_KEY, String(KAI.id));
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  localStorage.clear();
  vi.unstubAllGlobals();
});

const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

async function openHub(url = "/groups/4") {
  router = createMemoryRouter([{ path: "/groups/:id", element: h(GroupHub) }], { initialEntries: [url] });
  await act(async () => {
    root.render(h(ViewerProvider, null, h(RouterProvider, { router })));
  });
  await settle();
}

const tab = (label) => [...container.querySelectorAll("[role=tab]")].find((t) => t.textContent === label);
const selected = () => container.querySelector("[role=tab][aria-selected=true]").textContent;
const panel = (key) => container.querySelector(`#hub-panel-${key}`);
const insightsFetches = () => fetchMock.mock.calls.filter(([url]) => url === "/api/groups/4/insights").length;
const click = (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const key = (el, k) => act(async () => { el.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true })); });

test("Outings is the default tab; History and Insights aren't loaded yet", async () => {
  await openHub();
  expect(selected()).toBe("Outings");
  expect(panel("outings").hidden).toBe(false);
  expect(panel("history")).toBeNull();
  expect(panel("insights")).toBeNull();
  expect(insightsFetches()).toBe(0);
  // Open first, then settled.
  const headings = [...panel("outings").querySelectorAll("h2")].map((x) => x.textContent);
  expect(headings.indexOf("Open outings")).toBeLessThan(headings.indexOf("Settled outings"));
  expect(panel("outings").textContent).toContain("Add an outing");
});

test("the header keeps the group, the viewer's balance and Settle up above the tabs", async () => {
  await openHub("/groups/4?tab=history");
  const header = container.querySelector(".hub-header");
  expect(header.textContent).toContain("Roommates");
  expect(header.textContent).toContain("You owe $19.00 · 1 open outing");
  expect([...header.querySelectorAll("button")].map((b) => b.textContent)).toContain("Settle up");
});

test("clicking a tab puts it in the URL and shows its panel", async () => {
  await openHub();
  await click(tab("History"));
  expect(router.state.location.search).toBe("?tab=history");
  expect(selected()).toBe("History");
  expect(panel("history").hidden).toBe(false);
  expect(panel("outings").hidden).toBe(true);
  expect(panel("history").textContent).toContain("Sample settle-up");
  await click(tab("Outings"));
  expect(router.state.location.search).toBe("");   // the default has no param
});

test("opening a link to ?tab=insights opens Insights and fetches it once", async () => {
  await openHub("/groups/4?tab=insights");
  expect(selected()).toBe("Insights");
  expect(insightsFetches()).toBe(1);
  await click(tab("Outings"));
  await click(tab("Insights"));
  await settle();
  expect(insightsFetches()).toBe(1);   // the tab stayed mounted, hidden
});

test("back and forward move between tabs", async () => {
  await openHub();
  await click(tab("History"));
  await click(tab("Insights"));
  await act(async () => { await router.navigate(-1); });
  expect(selected()).toBe("History");
  await act(async () => { await router.navigate(-1); });
  expect(selected()).toBe("Outings");
  await act(async () => { await router.navigate(1); });
  expect(selected()).toBe("History");
});

test("an unknown tab falls back to Outings", async () => {
  await openHub("/groups/4?tab=bogus");
  expect(selected()).toBe("Outings");
});

test("arrow keys, Home and End move focus and selection", async () => {
  await openHub();
  tab("Outings").focus();
  await key(tab("Outings"), "ArrowRight");
  expect(selected()).toBe("History");
  expect(document.activeElement).toBe(tab("History"));
  await key(tab("History"), "End");
  expect(selected()).toBe("Activity");
  await key(tab("Activity"), "ArrowRight");   // wraps
  expect(selected()).toBe("Outings");
  await key(tab("Outings"), "ArrowLeft");     // wraps back
  expect(selected()).toBe("Activity");
  await key(tab("Activity"), "Home");
  expect(selected()).toBe("Outings");
  expect(document.activeElement).toBe(tab("Outings"));
});

test("tabs and panels are wired for screen readers", async () => {
  await openHub("/groups/4?tab=history");
  expect(container.querySelector("[role=tablist]").getAttribute("aria-label")).toBe("Roommates sections");
  for (const t of container.querySelectorAll("[role=tab]")) {
    const isSelected = t.getAttribute("aria-selected") === "true";
    expect(t.tabIndex).toBe(isSelected ? 0 : -1);   // roving: Tab enters the list once
    const p = document.getElementById(t.getAttribute("aria-controls"));
    if (p) expect(p.getAttribute("aria-labelledby")).toBe(t.id);
  }
  expect(panel("history").getAttribute("role")).toBe("tabpanel");
});

test("tab helpers", () => {
  expect(HUB_TABS.map((t) => t.key)).toEqual(["outings", "history", "insights", "activity"]);
  expect(tabFromSearch(new URLSearchParams("tab=insights"))).toBe("insights");
  expect(tabFromSearch(new URLSearchParams(""))).toBe("outings");
  expect(tabFromSearch(new URLSearchParams("tab=nope"))).toBe("outings");
  expect(searchForTab("outings")).toEqual({});
  expect(searchForTab("history")).toEqual({ tab: "history" });
  expect(nextTabIndex("ArrowRight", 2, 3)).toBe(0);
  expect(nextTabIndex("ArrowLeft", 0, 3)).toBe(2);
  expect(nextTabIndex("End", 0, 3)).toBe(2);
  expect(nextTabIndex("Enter", 0, 3)).toBeNull();
});
