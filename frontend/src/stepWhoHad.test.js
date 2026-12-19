// @vitest-environment jsdom
//
// Step 4, who had what (phone polish 2): Everyone and Clear in each item's
// header row (decision 75), one "Save these people" under the items for the
// selection changed last (decision 127), and the share strip above Back/Next
// (decision 142). The shares come from the preview API; nothing is added up here.

import { act, createElement as h, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import StepWhoHad from "./pages/steps/StepWhoHad.jsx";
import { emptyItem, emptyReceipt } from "./draft.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const MEMBERS = [{ id: 1, name: "Alex" }, { id: 2, name: "Bob" }, { id: 3, name: "Cam" }];
const PREVIEW = { people: [
  { id: 1, name: "Alex", share_cents: 875 },
  { id: 2, name: "Bob", share_cents: 929 },
  { id: 3, name: "Cam", share_cents: 307 },
] };

let root;
let container;
let preview;

function startDraft(kind = "itemized") {
  const receipt = { ...emptyReceipt(1, 1), label: "Coffee", kind,
    items: [{ ...emptyItem(), name: "Latte", price: "5.75" },
            { ...emptyItem(), name: "Muffin", price: "7.00" }],
    total: "12.75" };
  return { groupId: 9, title: "Coffee", date: "", receipts: [receipt], current: 0 };
}

function Page({ start }) {
  const [draft, setDraft] = useState(start);
  const receipt = draft.receipts[0];
  const setReceipt = (change) => setDraft((d) => ({
    ...d, receipts: [{ ...d.receipts[0], ...change(d.receipts[0]) }] }));
  return h(StepWhoHad, { draft, receipt, setReceipt, goTo() {},
                         group: { data: { id: 9, members: MEMBERS } } });
}

beforeEach(() => {
  preview = async () => ({ ok: true, status: 200, json: async () => PREVIEW });
  vi.stubGlobal("fetch", vi.fn(async (url, options) => (url.endsWith("/outings/preview")
    ? preview(url, options) : { ok: true, status: 200, json: async () => [] })));
  container = document.body.appendChild(document.createElement("div"));
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const show = async (kind) => {
  await act(async () => root.render(h(Page, { start: startDraft(kind) })));
};
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const cards = () => [...container.querySelectorAll(".card.who-item")];
const tap = (el) => act(async () => el.dispatchEvent(new MouseEvent("click", { bubbles: true })));
const chip = (card, name) => [...card.querySelectorAll(".chip")].find((c) => c.textContent.includes(name));
const button = (within, text) => [...within.querySelectorAll("button")].find((b) => b.textContent === text);
const strip = () => container.querySelector(".step-footer .share-strip");

test("Everyone and Clear sit in each item's header row, next to the name", async () => {
  await show();
  expect(cards()).toHaveLength(2);
  for (const card of cards()) {
    const header = card.querySelector(".who-item-header");
    expect(header.querySelector(".item-title")).not.toBeNull();
    expect(button(header, "Everyone")).toBeDefined();
    expect(button(header, "Clear")).toBeDefined();
  }
});

test("Save these people: never inside an item, once under the items", async () => {
  await show();
  const [latte] = cards();
  await tap(chip(latte, "Bob"));
  await tap(chip(cards()[0], "Cam"));
  for (const card of cards()) expect(card.textContent).not.toContain("Save these people");
  const offers = [...container.querySelectorAll("button")]
    .filter((b) => b.textContent.startsWith("Save these people"));
  expect(offers).toHaveLength(1);
  expect(offers[0].textContent).toBe("Save these people (Bob, Cam)");
});

test("the strip counts the items that still need someone", async () => {
  await show();
  expect(strip().textContent).toBe("2 items still need someone");
  await tap(button(cards()[0], "Everyone"));
  expect(strip().textContent).toBe("1 item still needs someone");
});

test("an even split with nobody picked says so in the strip", async () => {
  await show("even");
  expect(strip().textContent).toBe("Tap who's splitting it");
});

test("once everyone has someone, the strip shows the API's shares", async () => {
  await show();
  for (const card of cards()) await tap(button(card, "Everyone"));
  await wait(350);   // the preview is debounced 300ms
  const people = [...strip().querySelectorAll(".strip-person")];
  expect(people.map((p) => p.getAttribute("aria-label")))
    .toEqual(["Alex $8.75", "Bob $9.29", "Cam $3.07"]);
  expect(people.map((p) => p.querySelector(".avatar").textContent)).toEqual(["A", "B", "C"]);
  expect(strip().querySelector(".strip-more")).toBeNull();
});

test("a failed preview says so in the strip", async () => {
  preview = async () => ({ ok: false, status: 500, json: async () => ({ error: "busy" }) });
  await show();
  for (const card of cards()) await tap(button(card, "Everyone"));
  await wait(350);
  expect(strip().textContent).toBe("Couldn't work out the shares");
});
