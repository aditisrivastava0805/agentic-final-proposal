// @vitest-environment jsdom
//
// The celebration mounts once per settle-up completion, never again on a
// re-render or a refresh, and shows no particles under reduced motion
// (decision 94). Renders the real hook and component with React's own
// createRoot; no canvas drawing happens (getContext and rAF are stubbed).

import { act, createElement as h } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import Celebration, { useCelebration } from "./components/Celebration.jsx";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let getContext;
let root;
let container;

function Harness({ view, fromApprove = false }) {
  const [mode, done] = useCelebration(view, fromApprove);
  return h("div", null,
    mode === "burst" && h(Celebration, { onDone: done }),
    h("h1", { className: mode === "static" ? "celebrate-pop" : "" }, mode ? "Everyone's been asked! 🎉" : "…"));
}

function mount() {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
}
const render = (props) => act(() => root.render(h(Harness, props)));
const canvases = () => container.querySelectorAll("canvas.confetti-overlay").length;
const heading = () => container.querySelector("h1");

const sending = { id: 1, state: "sending", payment_count: 6 };
const completed = () => ({ id: 1, state: "completed", payment_count: 6 });

beforeEach(() => {
  sessionStorage.clear();
  const ctx = new Proxy({}, { get: () => () => {} });        // every drawing call is a no-op
  getContext = vi.fn(() => ctx);
  HTMLCanvasElement.prototype.getContext = getContext;
  vi.stubGlobal("requestAnimationFrame", vi.fn(() => 1));  // frames never run
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
  vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: false })));
  mount();
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

test("the confetti mounts once on completion, not again on a re-render or a refresh", () => {
  render({ view: sending });
  expect(canvases()).toBe(0);

  render({ view: completed() });
  expect(canvases()).toBe(1);
  expect(getContext).toHaveBeenCalledTimes(1);

  // The next poll brings an equal but new object: no second burst, no remount.
  render({ view: completed() });
  render({ view: completed() });
  expect(canvases()).toBe(1);
  expect(getContext).toHaveBeenCalledTimes(1);

  // A refresh: a fresh page that first sees it already completed.
  act(() => root.unmount());
  mount();
  render({ view: completed() });
  expect(canvases()).toBe(0);

  // Even arriving "from Approve" again (back/forward), this settle-up was
  // already celebrated in this tab.
  act(() => root.unmount());
  mount();
  render({ view: completed(), fromApprove: true });
  expect(canvases()).toBe(0);
  expect(getContext).toHaveBeenCalledTimes(1);
});

test("arriving from Approve celebrates even if sending finished before the first read", () => {
  render({ view: completed(), fromApprove: true });
  expect(canvases()).toBe(1);
});

test("reduced motion: no particles, a static 🎉 heading with its scale-in class", () => {
  vi.stubGlobal("matchMedia", vi.fn((query) => ({ matches: query === "(prefers-reduced-motion: reduce)" })));
  render({ view: sending });
  render({ view: completed() });
  expect(canvases()).toBe(0);
  expect(getContext).not.toHaveBeenCalled();
  expect(heading().className).toBe("celebrate-pop");
  expect(heading().textContent).toContain("🎉");
});

test("when it can't draw, it removes itself and keeps the 🎉", () => {
  HTMLCanvasElement.prototype.getContext = vi.fn(() => null);
  render({ view: sending });
  render({ view: completed() });
  expect(canvases()).toBe(0);
  expect(heading().textContent).toContain("🎉");
});
