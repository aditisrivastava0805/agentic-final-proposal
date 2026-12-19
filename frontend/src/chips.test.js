// @vitest-environment jsdom
//
// Person chips (phone polish 2, item 3): the check mark has a fixed slot, so a
// chip is the same width selected or not and a row of chips doesn't reflow.

import { act, createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test } from "vitest";
import PersonChip from "./components/PersonChip.jsx";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let root;
let container;

beforeEach(() => {
  container = document.body.appendChild(document.createElement("div"));
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

const chip = (selected) => {
  act(() => root.render(h(PersonChip, { person: { id: 1, name: "Bob" }, selected, onToggle() {} })));
  return container.querySelector(".chip");
};

test("an unselected chip keeps an empty, hidden slot for the check", () => {
  const check = chip(false).querySelector(".chip-check");
  expect(check).not.toBeNull();
  expect(check.classList.contains("chip-check-off")).toBe(true);
  expect(check.getAttribute("aria-hidden")).toBe("true");
});

test("a selected chip shows the check in the same slot", () => {
  const check = chip(true).querySelector(".chip-check");
  expect(check.textContent).toBe("✓");
  expect(check.classList.contains("chip-check-off")).toBe(false);
});

test("the avatar letter stays", () => {
  expect(chip(true).querySelector(".avatar").textContent).toBe("B");
});
