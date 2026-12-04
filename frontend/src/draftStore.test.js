import { describe, expect, test } from "vitest";
import { emptyItem, emptyReceipt, newDraft, reserveRowIds } from "./draft.js";
import { DRAFT_KEY, clearDraft, draftFits, draftHasContent, loadDraft, saveDraft } from "./draftStore.js";
import { keyForBody } from "./settleup.js";

function memoryStorage(initial = {}) {
  const data = { ...initial };
  return {
    getItem: (k) => (k in data ? data[k] : null),
    setItem: (k, v) => { data[k] = String(v); },
    removeItem: (k) => { delete data[k]; },
    data,
  };
}

const throwing = {
  getItem() { throw new Error("blocked"); },
  setItem() { throw new Error("blocked"); },
  removeItem() { throw new Error("blocked"); },
};

function typedDraft() {
  const receipt = emptyReceipt(1, 3);
  receipt.items = [{ ...emptyItem(), name: "Ramen", price: "14.50", sharedBy: [1, 3] }];
  receipt.tax = "1.20";
  return { ...newDraft(), groupId: 1, title: "Lunch", receipts: [receipt] };
}

describe("draft storage (decision 89)", () => {
  test("a saved draft comes back as it was, with its step and Save key", () => {
    const storage = memoryStorage();
    const saved = { draft: typedDraft(), step: 4, saveKey: { body: "{}", key: "k-1" }, openedKey: "abc" };
    expect(saveDraft(saved, storage)).toBe(true);
    expect(loadDraft(storage)).toEqual(saved);
  });

  test("nothing saved, corrupt JSON, or something that isn't a draft gives null", () => {
    expect(loadDraft(memoryStorage())).toBeNull();
    expect(loadDraft(memoryStorage({ [DRAFT_KEY]: "{not json" }))).toBeNull();
    expect(loadDraft(memoryStorage({ [DRAFT_KEY]: JSON.stringify({ draft: {}, step: 2 }) }))).toBeNull();
    const badStep = { draft: typedDraft(), step: 9, saveKey: null };
    expect(loadDraft(memoryStorage({ [DRAFT_KEY]: JSON.stringify(badStep) }))).toBeNull();
    const floatPayer = typedDraft();
    floatPayer.receipts[0].payerId = 1.5;
    const bad = { draft: floatPayer, step: 2, saveKey: null };
    expect(loadDraft(memoryStorage({ [DRAFT_KEY]: JSON.stringify(bad) }))).toBeNull();
  });

  test("storage that throws or is missing never breaks the flow", () => {
    expect(loadDraft(throwing)).toBeNull();
    expect(saveDraft({ draft: typedDraft(), step: 1, saveKey: null }, throwing)).toBe(false);
    expect(() => clearDraft(throwing)).not.toThrow();
    expect(loadDraft(null)).toBeNull();
    expect(saveDraft({}, null)).toBe(false);
  });

  test("clearDraft forgets it", () => {
    const storage = memoryStorage();
    saveDraft({ draft: typedDraft(), step: 2, saveKey: null }, storage);
    clearDraft(storage);
    expect(loadDraft(storage)).toBeNull();
  });
});

describe("which draft the flow starts with", () => {
  const saved = { draft: typedDraft(), step: 3, saveKey: null, openedKey: "visit-1" };

  test("a refresh (same location key) always picks it up", () => {
    expect(draftFits(saved, "visit-1", 2)).toBe(true);
  });
  test("opening the flow again picks it up for the same group or no group", () => {
    expect(draftFits(saved, "visit-2", 1)).toBe(true);
    expect(draftFits(saved, "visit-2", null)).toBe(true);
  });
  test("a hub for a different group starts fresh", () => {
    expect(draftFits(saved, "visit-2", 2)).toBe(false);
    expect(draftFits(null, "visit-1", null)).toBe(false);
  });
  test("an untouched draft isn't announced as restored", () => {
    expect(draftHasContent(saved)).toBe(true);
    expect(draftHasContent({ draft: newDraft(), step: 1, saveKey: null })).toBe(false);
  });
});

test("after restoring, new rows don't reuse a restored row's id", () => {
  const draft = typedDraft();
  draft.receipts[0].items[0].rowId = 10_000;
  reserveRowIds(draft);
  expect(emptyItem().rowId).toBeGreaterThan(10_000);
});

test("a refresh keeps Save's key for the same outing, so a resend is a repeat", () => {
  const body = { title: "Lunch", receipts: [] };
  const first = keyForBody(null, body, () => "key-A");
  // Saved with the draft, then read back after a refresh:
  const restored = JSON.parse(JSON.stringify(first));
  expect(keyForBody(restored, body, () => "key-B").key).toBe("key-A");
  expect(keyForBody(restored, { ...body, title: "Dinner" }, () => "key-B").key).toBe("key-B");
});
