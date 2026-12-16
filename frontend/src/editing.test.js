// S-C: editing a saved outing with the add-outing flow (decisions 123, 124).
import { readFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import { draftFromSaved, emptyReceipt, newDraft, toApiOuting } from "./draft.js";
import { draftFits, loadDraft, saveDraft } from "./draftStore.js";

const FIXTURES = new URL("../../tests/fixtures/groups/", import.meta.url);
const group = JSON.parse(readFileSync(new URL("group_two_outings.json", FIXTURES)));
const IDS = { Alex: 1, Blair: 2, Casey: 3, Drew: 4, Emery: 5, Finley: 6, Gray: 7 };

// What GET /api/outings/<id>/edit returns: the body PUT takes, person ids sorted.
function savedBody(outing, date) {
  const receipts = outing.receipts.map((r) => {
    const out = { label: r.id, payer_id: IDS[r.payer] };
    if (r.items) {
      Object.assign(out, {
        kind: "itemized", tax_cents: r.tax_cents, tip_cents: r.tip_cents,
        items: r.items.map((i) => ({ name: i.name, price_cents: i.price_cents,
                                     shared_by: i.shared_by.map((n) => IDS[n]).sort((a, b) => a - b) })),
      });
    } else {
      Object.assign(out, { kind: "even", total_cents: r.total_cents,
                           split_evenly_among: r.split_evenly_among.map((n) => IDS[n]) });
    }
    return { ...out, printed_total_cents: null };
  });
  const body = { title: outing.title, receipts };
  if (date) body.date = date;
  return body;
}

describe("saved outing -> draft -> body", () => {
  test.each(group.outings.map((o) => [o.title, o]))("%s comes back unchanged", (_title, outing) => {
    const body = savedBody(outing, "2026-11-20");
    const draft = draftFromSaved({ id: 9, group_id: 1, revision: 3, locked: false, body });
    expect(draft.editing).toEqual({ outingId: 9, revision: 3 });
    expect(draft.groupId).toBe(1);
    // Untouched, the draft saves as exactly what was loaded.
    expect(toApiOuting(draft)).toEqual(body);
  });

  test("no date stays no date", () => {
    const body = savedBody(group.outings[1]);
    const draft = draftFromSaved({ id: 2, group_id: 1, revision: 1, locked: false, body });
    expect(draft.date).toBe("");
    expect(toApiOuting(draft)).toEqual(body);
  });
});

function memoryStorage() {
  const data = {};
  return { getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = String(v); },
           removeItem: (k) => { delete data[k]; } };
}

describe("edit drafts in storage", () => {
  const body = savedBody(group.outings[1]);
  const edit = draftFromSaved({ id: 2, group_id: 1, revision: 1, locked: false, body });

  test("an edit draft survives storage", () => {
    const storage = memoryStorage();
    saveDraft({ draft: edit, step: 5, saveKey: null, openedKey: "k" }, storage);
    expect(loadDraft(storage).draft.editing).toEqual({ outingId: 2, revision: 1 });
  });

  test("a bad editing field is ignored", () => {
    const storage = memoryStorage();
    saveDraft({ draft: { ...edit, editing: { outingId: "2" } }, step: 5, saveKey: null }, storage);
    expect(loadDraft(storage)).toBeNull();
  });

  test("an edit draft fits only the same outing at the same revision", () => {
    const saved = { draft: edit, step: 5, saveKey: null, openedKey: "k" };
    expect(draftFits(saved, "k", null, { outingId: 2, revision: 1 })).toBe(true);
    expect(draftFits(saved, "k", null, { outingId: 2, revision: 2 })).toBe(false);  // a friend edited
    expect(draftFits(saved, "k", null, { outingId: 3, revision: 1 })).toBe(false);
    expect(draftFits(saved, "k", null)).toBe(false);   // a new outing never picks it up
    expect(draftFits(saved, "other", 1)).toBe(false);
  });

  test("a new-outing draft never fills an edit", () => {
    const fresh = { draft: { ...newDraft(), groupId: 1, title: "Lunch", receipts: [emptyReceipt()] },
                    step: 2, saveKey: null, openedKey: "k" };
    expect(draftFits(fresh, "k", null, { outingId: 2, revision: 1 })).toBe(false);
    expect(draftFits(fresh, "k", null)).toBe(true);
  });
});
