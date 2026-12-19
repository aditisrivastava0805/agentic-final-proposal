// @vitest-environment jsdom
//
// Step 2's "Import a sample receipt" (phone polish 2, item 9, and a bug): an
// import replaces every receipt in the draft, so it's offered only while no
// receipt has amounts. Before, receipt 2 of "Add another receipt" offered it
// and an import would have wiped receipt 1.

import { act, createElement as h, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import StepReceipt from "./pages/steps/StepReceipt.jsx";
import { emptyItem, emptyReceipt } from "./draft.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let root;
let container;

function Page({ start }) {
  const [draft, setDraft] = useState(start);
  const receipt = draft.receipts[draft.current];
  const setReceipt = (change) => setDraft((d) => ({
    ...d, receipts: d.receipts.map((r, i) => (i === d.current ? { ...r, ...change(r) } : r)) }));
  return h(StepReceipt, { draft, setDraft, receipt, setReceipt, goTo() {},
                          group: { data: { id: 9, members: [{ id: 1, name: "Alex" }] } } });
}

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ scanner: null }) })));
  container = document.body.appendChild(document.createElement("div"));
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const show = (draft) => act(async () => root.render(h(Page, { start: draft })));
const offered = () => [...container.querySelectorAll("button")]
  .some((b) => b.textContent === "Import a sample receipt");
const draftOf = (...receipts) => ({ groupId: 9, title: "", date: "", receipts, current: receipts.length - 1 });

test("offered on an empty draft", async () => {
  await show(draftOf(emptyReceipt(1, 1)));
  expect(offered()).toBe(true);
});

test("hidden once an item is typed", async () => {
  await show(draftOf(emptyReceipt(1, 1)));
  const name = container.querySelector("input[aria-label='Item 1 name']");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(name, "Latte");
    name.dispatchEvent(new Event("input", { bubbles: true }));
  });
  expect(offered()).toBe(false);
});

test("bug: not offered on receipt 2 when receipt 1 is filled in", async () => {
  const first = { ...emptyReceipt(1, 1), items: [{ ...emptyItem(), name: "Latte", price: "5.75" }] };
  await show(draftOf(first, emptyReceipt(2, 1)));
  expect(offered()).toBe(false);
});
