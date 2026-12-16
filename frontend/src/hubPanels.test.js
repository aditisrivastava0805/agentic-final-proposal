// @vitest-environment jsdom
//
// Bug: on the group hub, all three tab panels showed at once. A visited panel
// stays mounted with the `hidden` attribute (decision 105), but TabPanel also
// has the .stack class, and app.css's `.stack { display: flex }` beat the
// browser's built-in `[hidden] { display: none }`. hubTabs.test.js only read
// the attribute, so it passed. This test loads the real stylesheets and checks
// what is actually displayed.

import { readFileSync } from "node:fs";
import { act, createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ViewerProvider } from "./components/Viewer.jsx";
import GroupHub from "./pages/GroupHub.jsx";
import { VIEWER_KEY } from "./viewer.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// Read from disk: vitest replaces CSS imports (even ?raw) with empty strings.
const css = (name) => readFileSync(`${import.meta.dirname}/${name}`, "utf8");

const KAI = { id: 13, name: "Kai" };
const NOOR = { id: 16, name: "Noor" };

// A group with an open outing, a finished settle-up, and insights.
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
    settle_ups: [{ id: 5, created_at: "2026-09-30T19:00:00+00:00", completed_at: "2026-09-30T19:00:05+00:00",
                   payment_count: 1, state: "completed", seeded: false, paid_count: 1 }],
    requests_sent_count: 1, paid_count: 1, unpaid_payments: [],
  },
  "/api/groups/4/insights": {
    outing_count: 2, total_spent_cents: 14500, people: [], average_tip: null,
    netting: { settle_ups: [], separate: 0, netted: 0, saved: 0 }, awards: [],
  },
  // S-D: the Activity tab (decision 136).
  "/api/groups/4/activity": [
    { id: 1, kind: "outing_added", text: "Noor added Friendsgiving groceries", actor: NOOR,
      created_at: "2026-11-28T20:00:00+00:00", seeded: true, outing_id: 9, settle_up_id: null },
  ],
};

// Text found only in each panel.
const MARKER = {
  outings: "Friendsgiving groceries",
  history: "Requests sent",
  insights: "Group insights",
  activity: "What's happened",
};

let root;
let container;
let styles;
let router;

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url) => ({ ok: true, status: 200, json: async () => RESPONSES[url] })));
  localStorage.setItem(VIEWER_KEY, String(KAI.id));
  styles = document.createElement("style");
  styles.textContent = css("tokens.css") + "\n" + css("app.css");
  document.head.appendChild(styles);
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  styles.remove();
  localStorage.clear();
  vi.unstubAllGlobals();
});

const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

async function openHub(url) {
  router = createMemoryRouter([{ path: "/groups/:id", element: h(GroupHub) }], { initialEntries: [url] });
  await act(async () => {
    root.render(h(ViewerProvider, null, h(RouterProvider, { router })));
  });
  await settle();
}

const tab = (label) => [...container.querySelectorAll("[role=tab]")].find((t) => t.textContent === label);
const click = async (el) => {
  await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
  await settle();
};

/** Displayed: neither the element nor any ancestor computes to display: none. */
function displayed(el) {
  for (let node = el; node && node !== document; node = node.parentElement) {
    if (getComputedStyle(node).display === "none") return false;
  }
  return true;
}

/** The panels whose marker text is on screen. A panel never visited isn't in
 *  the document at all; a visited one is mounted but must not be displayed. */
function visiblePanels() {
  return Object.entries(MARKER)
    .filter(([key, text]) => {
      const panel = container.querySelector(`#hub-panel-${key}`);
      return panel && panel.textContent.includes(text) && displayed(panel);
    })
    .map(([key]) => key);
}

test("each tab shows only its own panel, even after all three were visited", async () => {
  await openHub("/groups/4");
  expect(visiblePanels()).toEqual(["outings"]);
  await click(tab("History"));
  expect(visiblePanels()).toEqual(["history"]);
  await click(tab("Insights"));
  expect(visiblePanels()).toEqual(["insights"]);
  await click(tab("Activity"));
  expect(visiblePanels()).toEqual(["activity"]);
  // All four are mounted now; going back must still hide the other three.
  await click(tab("Outings"));
  expect(visiblePanels()).toEqual(["outings"]);
  await click(tab("History"));
  expect(visiblePanels()).toEqual(["history"]);
  await click(tab("Activity"));
  expect(visiblePanels()).toEqual(["activity"]);
});

test("?tab=activity on load shows only Activity", async () => {
  await openHub("/groups/4?tab=activity");
  expect(visiblePanels()).toEqual(["activity"]);
  await click(tab("Insights"));
  expect(visiblePanels()).toEqual(["insights"]);
});

test("?tab=history on load shows only History", async () => {
  await openHub("/groups/4?tab=history");
  expect(visiblePanels()).toEqual(["history"]);
  await click(tab("Outings"));
  expect(visiblePanels()).toEqual(["outings"]);
});
