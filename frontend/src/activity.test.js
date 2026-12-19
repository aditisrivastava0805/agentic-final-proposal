// @vitest-environment jsdom
//
// The hub's Activity tab (S-D, decisions 135, 136). The text comes from the
// API as is; the panel lays it out, links each entry, marks samples, and
// fetches again whenever the tab is selected again.

import { act, createElement as h, useState } from "react";
import { createRoot } from "react-dom/client";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import ActivityPanel, { activityLink, activityTime } from "./components/ActivityPanel.jsx";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const URL = "/api/groups/4/activity";
const ENTRIES = [
  { id: 3, kind: "marked_paid", text: "Drew marked $21.22 to Alex paid", actor: { id: 4, name: "Drew" },
    created_at: "2026-12-10T19:02:00+00:00", seeded: false, outing_id: null, settle_up_id: 7 },
  { id: 2, kind: "outing_deleted", text: "Blair deleted Coffee", actor: { id: 2, name: "Blair" },
    created_at: "2026-12-10T18:00:00+00:00", seeded: false, outing_id: null, settle_up_id: null },
  { id: 1, kind: "settled_up", text: "Settled up (4 requests)", actor: null,
    created_at: "2026-09-30T19:00:00+00:00", seeded: true, outing_id: null, settle_up_id: 1 },
];

let root;
let container;
let respond;

beforeEach(() => {
  respond = async () => ({ ok: true, status: 200, json: async () => ENTRIES });
  vi.stubGlobal("fetch", vi.fn((url, options) => respond(url, options)));
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const fetches = () => fetch.mock.calls.filter(([url]) => url === URL).length;

async function render(active = true) {
  const router = createMemoryRouter(
    [{ path: "/", element: h(ActivityPanel, { groupId: 4, active }) }], { initialEntries: ["/"] });
  await act(async () => { root.render(h(RouterProvider, { router })); });
  await settle();
  return router;
}

test("rows show the API's text, newest first, with links and sample pills", async () => {
  await render();
  const rows = [...container.querySelectorAll(".activity-line")];
  expect(rows.map((r) => r.querySelector("a, .activity-text > span").textContent)).toEqual([
    "Drew marked $21.22 to Alex paid", "Blair deleted Coffee", "Settled up (4 requests)"]);
  expect(rows[0].querySelector("a").getAttribute("href")).toBe("/settle-ups/7");
  expect(rows[1].querySelector("a")).toBeNull();               // a deleted outing: no link
  expect(rows[2].textContent).toContain("sample");
  expect(rows[0].textContent).not.toContain("sample");
  expect(rows[2].querySelector(".activity-icon")).not.toBeNull();   // no actor, no avatar
});

test("links go to the outing, else the settle-up", () => {
  expect(activityLink({ outing_id: 9, settle_up_id: null })).toBe("/outings/9");
  expect(activityLink({ outing_id: null, settle_up_id: 3 })).toBe("/settle-ups/3");
  expect(activityLink({ outing_id: null, settle_up_id: null })).toBeNull();
});

test("an empty feed says what will show up", async () => {
  respond = async () => ({ ok: true, status: 200, json: async () => [] });
  await render();
  expect(container.textContent).toContain("Nothing here yet.");
});

test("an error offers Try again", async () => {
  respond = async () => ({ ok: false, status: 500, json: async () => ({ error: "Something broke" }) });
  await render();
  expect(container.querySelector("[role=alert]").textContent).toContain("Something broke");
  respond = async () => ({ ok: true, status: 200, json: async () => ENTRIES });
  const retry = [...container.querySelectorAll("button")].find((b) => b.textContent === "Try again");
  await act(async () => { retry.click(); });
  await settle();
  expect(container.querySelectorAll(".activity-line")).toHaveLength(3);
});

test("loading shows a spinner", async () => {
  respond = () => new Promise(() => {});
  await render();
  expect(container.querySelector("[role=status]").textContent).toContain("Loading");
});

test("selecting the tab again fetches again", async () => {
  // Like the hub: the panel stays mounted while another tab is selected.
  let setActive;
  function Harness() {
    const [active, set] = useState(true);
    setActive = set;
    return h(ActivityPanel, { groupId: 4, active });
  }
  const router = createMemoryRouter([{ path: "/", element: h(Harness) }], { initialEntries: ["/"] });
  await act(async () => { root.render(h(RouterProvider, { router })); });
  await settle();
  expect(fetches()).toBe(1);
  await act(async () => setActive(false));   // another tab: no fetch
  await settle();
  expect(fetches()).toBe(1);
  await act(async () => setActive(true));    // back to Activity
  await settle();
  expect(fetches()).toBe(2);
  expect(container.querySelectorAll(".activity-line")).toHaveLength(3);
});

// --- phone polish 2 (decision 136) ----------------------------------------------------
// Dates are built in local time and passed as ISO strings, so these pass in any
// time zone.

test("times say Today and Yesterday, else the date", () => {
  const now = new Date(2026, 11, 17, 20, 30);
  const at = (...parts) => new Date(...parts).toISOString();
  const clock = (d) => d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  expect(activityTime(at(2026, 11, 17, 20, 24), now)).toBe(`Today · ${clock(new Date(2026, 11, 17, 20, 24))}`);
  expect(activityTime(at(2026, 11, 16, 9, 5), now)).toBe(`Yesterday · ${clock(new Date(2026, 11, 16, 9, 5))}`);
  const older = new Date(2026, 11, 10, 19, 2);
  expect(activityTime(older.toISOString(), now)).toBe(
    `${older.toLocaleDateString(undefined, { month: "short", day: "numeric" })} · ${clock(older)}`);
});

test("just after local midnight, a few minutes ago is still Today", () => {
  const now = new Date(2026, 11, 18, 0, 10);
  const justNow = new Date(2026, 11, 18, 0, 2);
  const lateLastNight = new Date(2026, 11, 17, 23, 55);
  expect(activityTime(justNow.toISOString(), now)).toMatch(/^Today · /);
  expect(activityTime(lateLastNight.toISOString(), now)).toMatch(/^Yesterday · /);
});

test("only rows with somewhere to go look tappable", async () => {
  await render();
  const [linked, deleted, seeded] = [...container.querySelectorAll(".activity-line")];
  for (const row of [linked, seeded]) {
    expect(row.querySelector("a.row-link")).not.toBeNull();
    expect(row.querySelector(".row-chevron")).not.toBeNull();
    expect(row.classList.contains("activity-line-linked")).toBe(true);
  }
  expect(deleted.querySelector(".row-link")).toBeNull();
  expect(deleted.querySelector(".row-chevron")).toBeNull();
  expect(deleted.classList.contains("activity-line-linked")).toBe(false);
});
