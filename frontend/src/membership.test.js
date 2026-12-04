// @vitest-environment jsdom
//
// Decision 104: only members can change a group. A non-member reading a hub
// sees it read-only: no Add an outing, no Settle up, and a note saying how to
// make changes. Every request carries X-Viewer-Id so the API can check too.

import { act, createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { requestHeaders } from "./api.js";
import { ViewerProvider } from "./components/Viewer.jsx";
import GroupHub from "./pages/GroupHub.jsx";
import { isMember, NOT_MEMBER_NOTE, VIEWER_KEY } from "./viewer.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ALEX = { id: 1, name: "Alex" };
const KAI = { id: 13, name: "Kai" };
const NOOR = { id: 16, name: "Noor" };

const RESPONSES = {
  "/api/people": [ALEX, KAI, NOOR],
  "/api/groups/4": {
    id: 4, name: "Roommates", members: [KAI, NOOR],
    outings: [{ id: 9, title: "Friendsgiving groceries", date: "2026-11-28", total_cents: 8500, status: "open" }],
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
    settle_ups: [],
  },
};

let root;
let container;
let fetchMock;

beforeEach(() => {
  fetchMock = vi.fn(async (url) => ({ ok: true, status: 200, json: async () => RESPONSES[url] }));
  vi.stubGlobal("fetch", fetchMock);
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

async function hubAs(person) {
  localStorage.setItem(VIEWER_KEY, String(person.id));
  await act(async () => {
    root.render(h(MemoryRouter, { initialEntries: ["/groups/4"] },
      h(ViewerProvider, null,
        h(Routes, null, h(Route, { path: "/groups/:id", element: h(GroupHub) })))));
  });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
}

const buttons = () => [...container.querySelectorAll("button")].map((b) => b.textContent);

test("a non-member sees the hub read-only, with the note", async () => {
  await hubAs(ALEX);
  expect(container.textContent).toContain("Roommates");
  expect(container.textContent).toContain("Friendsgiving groceries");   // reading stays open
  expect(buttons()).not.toContain("Add an outing");
  expect(buttons()).not.toContain("Settle up");
  expect(container.querySelector("[role=note]").textContent).toContain(NOT_MEMBER_NOTE);
});

test("a member sees Add an outing and Settle up, and no note", async () => {
  await hubAs(KAI);
  expect(buttons()).toContain("Add an outing");
  expect(buttons()).toContain("Settle up");
  expect(container.querySelector("[role=note]")).toBeNull();
});

test("every request carries the viewer", async () => {
  await hubAs(ALEX);
  const sent = fetchMock.mock.calls.map(([, init]) => init.headers["X-Viewer-Id"]);
  expect(sent.length).toBeGreaterThan(0);
  expect(new Set(sent)).toEqual(new Set(["1"]));
});

test("request headers", () => {
  expect(requestHeaders(true, 13)).toEqual({ "Content-Type": "application/json", "X-Viewer-Id": "13" });
  expect(requestHeaders(false, 13)).toEqual({ "X-Viewer-Id": "13" });
  expect(requestHeaders(false, null)).toEqual({});
});

test("isMember", () => {
  expect(isMember([KAI, NOOR], 13)).toBe(true);
  expect(isMember([KAI, NOOR], 1)).toBe(false);
  expect(isMember([KAI], null)).toBe(false);
  expect(isMember(undefined, 13)).toBe(false);
});
