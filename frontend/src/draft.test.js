import { readFileSync, readdirSync } from "node:fs";
import { describe, expect, test } from "vitest";
import {
  checkReceipt, emptyItem, emptyReceipt, fromApiReceipt, newDraft, toApiOuting,
  toApiReceipt, tryApiOuting, unassignedItems,
} from "./draft.js";

const FIXTURES = new URL("../../tests/fixtures/", import.meta.url);
const fixture = (key) => JSON.parse(readFileSync(new URL(`${key}.json`, FIXTURES)));
const SUSHI_PRINTED_TOTAL = 13166;

// The same mapping as tests/test_app.py's api_receipt: fixture names -> ids.
function apiReceipt(r, ids, printed = null) {
  const out = { label: r.id, payer_id: ids[r.payer] };
  if (r.items) {
    Object.assign(out, {
      kind: "itemized",
      items: r.items.map((i) => ({ name: i.name, price_cents: i.price_cents,
                                   shared_by: i.shared_by.map((n) => ids[n]) })),
      tax_cents: r.tax_cents, tip_cents: r.tip_cents,
    });
  } else {
    Object.assign(out, { kind: "even", total_cents: r.total_cents,
                         split_evenly_among: r.split_evenly_among.map((n) => ids[n]) });
  }
  out.printed_total_cents = printed;
  return out;
}

function idsFor(event) {
  const names = new Set();
  for (const r of event.receipts) {
    names.add(r.payer);
    for (const n of r.split_evenly_among ?? []) names.add(n);
    for (const item of r.items ?? []) item.shared_by.forEach((n) => names.add(n));
  }
  return Object.fromEntries([...names].sort().map((n, i) => [n, i + 1]));
}

function typed(overrides = {}) {
  const receipt = { ...emptyReceipt(), label: "Dinner", payerId: 1, ...overrides };
  return receipt;
}

function item(name, price, sharedBy = [1]) {
  return { ...emptyItem(), name, price, sharedBy };
}

describe("sample import round trip", () => {
  test("the sushi receipt becomes exactly the body test_app.py sends", () => {
    const event = fixture("sushi_dinner").input;
    const ids = idsFor(event);
    const api = apiReceipt(event.receipts[0], ids, SUSHI_PRINTED_TOTAL);
    expect(toApiReceipt(fromApiReceipt(api))).toEqual(api);
  });

  const keys = readdirSync(FIXTURES).filter((f) => f.endsWith(".json")).map((f) => f.slice(0, -5));
  test.each(keys)("%s: every receipt survives import -> draft -> body", (key) => {
    const event = fixture(key).input;
    const ids = idsFor(event);
    for (const r of event.receipts) {
      const api = apiReceipt(r, ids);
      expect(toApiReceipt(fromApiReceipt(api))).toEqual(api);
    }
  });
});

describe("typed receipts", () => {
  test("dollars become cents; blank rows, tax and tip are ignored or zero", () => {
    const receipt = typed({
      items: [item("Ramen", "14.50"), emptyItem(), item("Coupon", "-2", [1]), emptyItem()],
      printed: "",
    });
    expect(toApiReceipt(receipt)).toEqual({
      label: "Dinner", payer_id: 1, kind: "itemized",
      items: [{ name: "Ramen", price_cents: 1450, shared_by: [1] },
              { name: "Coupon", price_cents: -200, shared_by: [1] }],
      tax_cents: 0, tip_cents: 0, printed_total_cents: null,
    });
  });

  test("an even split", () => {
    const receipt = typed({ kind: "even", total: "$15.96", evenAmong: [1, 2, 3], printed: "15.96" });
    expect(toApiReceipt(receipt)).toEqual({
      label: "Dinner", payer_id: 1, kind: "even", total_cents: 1596,
      split_evenly_among: [1, 2, 3], printed_total_cents: 1596,
    });
  });

  test("step 3's body has amounts only, no people", () => {
    const receipt = typed({ items: [item("Tea", "3", [])], tax: "0.27", tip: "1", printed: "4.27" });
    expect(checkReceipt(receipt).amounts).toEqual({
      kind: "itemized", items: [{ name: "Tea", price_cents: 300 }],
      tax_cents: 27, tip_cents: 100, printed_total_cents: 427,
    });
  });
});

describe("errors", () => {
  test("each bad field is named", () => {
    const bad = item("", "12.345");
    const receipt = { ...typed({ items: [bad], tax: "-1", tip: "x", printed: "0" }),
                      label: " ", payerId: null };
    const { errors, amounts } = checkReceipt(receipt);
    expect(amounts).toBeNull();
    expect(Object.keys(errors).sort()).toEqual(
      ["label", `name-${bad.rowId}`, "payer", `price-${bad.rowId}`, "printed", "tax", "tip"].sort());
  });

  test("no items, and an even total of zero", () => {
    expect(checkReceipt(typed()).errors).toEqual({ items: "Add at least one item" });
    expect(checkReceipt(typed({ kind: "even", total: "0" })).errors)
      .toEqual({ total: "This needs to be more than $0.00" });
  });

  test("items with nobody on them are listed (decision 67)", () => {
    const lonely = item("Gyoza", "6", []);
    const receipt = typed({ items: [item("Ramen", "14"), lonely, emptyItem()] });
    expect(unassignedItems(receipt)).toEqual([lonely.rowId]);
    expect(() => toApiReceipt(receipt)).toThrow("Someone needs to be on every item");
    expect(unassignedItems(typed({ kind: "even", total: "5" }))).toEqual(["even"]);
  });
});

describe("outing body", () => {
  test("tryApiOuting names the first unfinished receipt instead of throwing", () => {
    const done = typed({ items: [item("Ramen", "14")] });
    const draft = { ...newDraft(), title: "Night out", receipts: [done, emptyReceipt(2)] };
    expect(tryApiOuting(draft)).toEqual({ body: null, unfinished: 1, error: "Who paid this bill?" });
    const ok = tryApiOuting({ ...draft, receipts: [done] });
    expect(ok.unfinished).toBeNull();
    expect(ok.body).toEqual(toApiOuting({ ...draft, receipts: [done] }));
  });

  test("title is trimmed and a blank date is left out", () => {
    const draft = { ...newDraft(), title: "  Sushi night ",
                    receipts: [typed({ items: [item("Ramen", "14")] })] };
    const body = toApiOuting(draft);
    expect(body.title).toBe("Sushi night");
    expect("date" in body).toBe(false);
    expect(toApiOuting({ ...draft, date: "2026-11-20" }).date).toBe("2026-11-20");
  });
});
