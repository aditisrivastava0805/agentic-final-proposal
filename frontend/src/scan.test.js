// @vitest-environment jsdom
//
// Scan receipt (X3). The scan itself is Python; this is filling in the editor.

import { act, createElement as h, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import ScanReceipt, { isTouchScreen } from "./components/ScanReceipt.jsx";
import { checkReceipt, emptyReceipt, fromScan, hasAmounts, scanWarnings, unassignedItems } from "./draft.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const SCANNED = {
  label: "Diner",
  items: [{ name: "Toast", price_cents: null }, { name: "Coupon", price_cents: -500 }],
  tax_cents: 247, tip_cents: 0, printed_total_cents: 3829,
};
const CLEAN = {
  draft: { ...SCANNED, items: [{ name: "Toast", price_cents: 3582 }] }, flags: [],
};

describe("fromScan", () => {
  const before = { ...emptyReceipt(1, 7), label: "Brunch", kind: "even" };
  const after = { ...before, ...fromScan(SCANNED, before) };

  test("keeps the payer, fills the editor, assigns nobody", () => {
    expect(after).toMatchObject({ payerId: 7, label: "Diner", kind: "itemized",
                                  tax: "2.47", tip: "0.00", printed: "38.29" });
    expect(after.items.map((i) => [i.name, i.price])).toEqual([["Toast", ""], ["Coupon", "-5.00"]]);
    expect(unassignedItems(after)).toHaveLength(2);
  });
  test("a blank price has to be filled in before Next", () => {
    expect(checkReceipt(after).errors).toEqual({ [`price-${after.items[0].rowId}`]: "Enter an amount like 12.50" });
  });
  test("no name found keeps the typed one", () => {
    expect(fromScan({ ...SCANNED, label: "Receipt" }, before).label).toBe("Brunch");
  });
  test("unreadable tax and total are blank", () => {
    expect(fromScan({ ...SCANNED, tax_cents: null, printed_total_cents: null }, before))
      .toMatchObject({ tax: "", printed: "" });
  });
});

test("hasAmounts ignores the name and payer", () => {
  expect(hasAmounts({ ...emptyReceipt(1, 7), label: "Brunch" })).toBe(false);
  expect(hasAmounts({ ...emptyReceipt(), tip: "1" })).toBe(true);
});

describe("scanWarnings", () => {
  test("none when it adds up", () => expect(scanWarnings(CLEAN)).toEqual([]));
  test("the amounts come from the API", () => {
    const [text] = scanWarnings({ ...CLEAN, flags: [{ code: "total_mismatch", computed_cents: 13166, printed_cents: 13266 }] });
    expect(text).toContain("$131.66");
    expect(text).toContain("$132.66");
  });
  test("an item below the summary has its own warning", () => {
    const [text] = scanWarnings({ ...CLEAN, flags: [{ code: "item_after_summary", line: 6 }] });
    expect(text).toContain("below the subtotal");
  });
  test("two unreadable lines are one warning; a blank tax is named", () => {
    const flags = [{ code: "bad_amount", line: 1 }, { code: "bad_amount", line: 3 }];
    const warnings = scanWarnings({ draft: { ...SCANNED, tax_cents: null }, flags });
    expect(warnings).toHaveLength(2);
    expect(warnings[1]).toContain("tax");
  });
});

describe("the button", () => {
  let root, box, current, scan, available;

  beforeEach(() => {
    available = { scanner: "vision" };
    scan = vi.fn(async () => ({ ok: true, json: async () => CLEAN }));
    vi.stubGlobal("fetch", vi.fn(async (url, options) => (
      options.method === "POST" ? scan(url, options) : { ok: true, json: async () => available })));
    box = document.body.appendChild(document.createElement("div"));
    root = createRoot(box);
  });
  afterEach(async () => {
    await act(async () => root.unmount());
    box.remove();
    vi.unstubAllGlobals();
  });

  function Page({ start }) {
    const [receipt, set] = useState(start);
    current = receipt;
    return h(ScanReceipt, { receipt, setReceipt: (change) => set((r) => ({ ...r, ...change(r) })) });
  }
  const show = (start = emptyReceipt(1, 7)) => act(async () => root.render(h(Page, { start })));
  const choose = (size = 10) => act(async () => {
    const input = box.querySelector("input[type=file]");
    const file = new File(["x"], "r.jpg", { type: "image/jpeg" });
    Object.defineProperty(file, "size", { value: size });
    Object.defineProperty(input, "files", { value: [file], configurable: true });
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
  const press = (text) => act(async () => {
    [...box.querySelectorAll("button")].find((b) => b.textContent === text).click();
  });

  test("hidden when the app can't scan", async () => {
    available = { scanner: null };
    await show();
    expect(box.textContent).toBe("");
  });

  test("fills the receipt, and the photo goes as is", async () => {
    await show();
    expect(box.textContent).toContain("Read on this Mac");
    await choose();
    expect(current.items[0]).toMatchObject({ name: "Toast", price: "35.82" });
    expect(current.payerId).toBe(7);
    expect(box.textContent).toContain("it adds up");
    const [, options] = scan.mock.calls[0];
    expect(options.body).toBeInstanceOf(File);
    expect(options.headers["Content-Type"]).toBe("image/jpeg");
  });

  test("asks before replacing what's typed", async () => {
    await show({ ...emptyReceipt(1, 7), tip: "9.99" });
    await choose();
    expect(current.tip).toBe("9.99");
    await press("Keep mine");
    expect(current.tip).toBe("9.99");
    await choose();
    await press("Replace");
    expect(current.tip).toBe("0.00");
  });

  test("shows the API's error and changes nothing", async () => {
    scan.mockResolvedValue({ ok: false, status: 422, json: async () => ({ error: "We couldn't read that receipt." }) });
    await show();
    await choose();
    expect(box.querySelector("[role=alert]").textContent).toContain("couldn't read");
    expect(hasAmounts(current)).toBe(false);
  });

  test("a huge photo is never sent", async () => {
    await show();
    await choose(11 * 1024 * 1024);
    expect(box.textContent).toContain("too big");
    expect(scan).not.toHaveBeenCalled();
  });

  test("cancelling drops a late answer", async () => {
    let answer;
    scan.mockImplementation(() => new Promise((resolve) => { answer = resolve; }));
    await show();
    await choose();
    expect(box.textContent).toContain("Reading your receipt");
    await press("Cancel");
    await act(async () => answer({ ok: true, json: async () => CLEAN }));
    expect(hasAmounts(current)).toBe(false);
  });

  // S-D (decision 141): on a phone, the camera or a photo already taken.
  const buttons = () => [...box.querySelectorAll("button")].map((b) => b.textContent);
  const fileInputs = () => [...box.querySelectorAll("input[type=file]")];

  test("on a laptop: one Scan receipt button, no camera", async () => {
    await show();
    expect(buttons()).toEqual(["Scan receipt"]);
    expect(fileInputs().map((i) => i.getAttribute("capture"))).toEqual([null]);
  });

  // Phone polish 2 (decision 141): a phone isn't the Mac doing the reading.
  test("on a phone the note names the computer, not this Mac", async () => {
    vi.stubGlobal("matchMedia", (query) => ({ matches: query === "(pointer: coarse)" }));
    await show();
    expect(box.textContent).toContain(
      "Read by the app on your computer, not sent anywhere else. The photo isn't saved.");
    expect(box.textContent).not.toContain("this Mac");
  });

  test("on a phone: Take a photo opens the rear camera, Choose a photo the library", async () => {
    vi.stubGlobal("matchMedia", (query) => ({ matches: query === "(pointer: coarse)" }));
    await show();
    expect(buttons()).toEqual(["Take a photo", "Choose a photo"]);
    const [cameraInput, libraryInput] = fileInputs();
    expect(cameraInput.getAttribute("capture")).toBe("environment");
    expect(libraryInput.getAttribute("capture")).toBeNull();
    const opened = vi.spyOn(cameraInput, "click").mockImplementation(() => {});
    await press("Take a photo");
    expect(opened).toHaveBeenCalledOnce();
  });

  test("on a phone, a camera photo fills the receipt like any other", async () => {
    vi.stubGlobal("matchMedia", (query) => ({ matches: query === "(pointer: coarse)" }));
    await show();
    await choose();   // the first file input is the camera's
    expect(current.items[0]).toMatchObject({ name: "Toast", price: "35.82" });
    expect(scan).toHaveBeenCalledOnce();
  });
});

describe("isTouchScreen", () => {
  test("a finger as the main pointer", () => {
    expect(isTouchScreen({ matchMedia: (q) => ({ matches: q === "(pointer: coarse)" }) })).toBe(true);
    expect(isTouchScreen({ matchMedia: () => ({ matches: false }) })).toBe(false);
  });
  test("no matchMedia, or one that throws, means a laptop", () => {
    expect(isTouchScreen({})).toBe(false);
    expect(isTouchScreen(undefined)).toBe(false);
    expect(isTouchScreen({ matchMedia: () => { throw new Error("nope"); } })).toBe(false);
  });
});
