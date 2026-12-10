// The add-outing draft survives a refresh (decision 89). It is kept in
// sessionStorage, so it belongs to one browser tab and disappears with it.
//
// Saved with it: the step, and the Save outing client_key with the body it was
// made for. Without the key, a Save whose response got lost, then a refresh and
// a second Save, would send a fresh key and create the outing twice; with it,
// the server recognizes the repeat (decision 59).
//
// Storage can be missing or throw (private windows, blocked site data), and a
// stored value can be stale or hand-edited, so every access is guarded and
// anything that doesn't look like a draft is ignored.

export const DRAFT_KEY = "billSplitter.outingDraft";

function defaultStorage() {
  try {
    return globalThis.sessionStorage ?? null;
  } catch {
    return null;
  }
}

const isInt = (v) => Number.isInteger(v);
const isText = (v) => typeof v === "string";
const isIdList = (v) => Array.isArray(v) && v.every(isInt);

function looksLikeReceipt(r) {
  return r !== null && typeof r === "object"
    && isText(r.label) && (r.payerId === null || isInt(r.payerId))
    && (r.kind === "itemized" || r.kind === "even")
    && Array.isArray(r.items)
    && r.items.every((i) => i !== null && typeof i === "object" && isInt(i.rowId)
      && isText(i.name) && isText(i.price) && isIdList(i.sharedBy))
    && [r.tax, r.tip, r.total, r.printed].every(isText) && isIdList(r.evenAmong);
}

function looksLikeSaved(v) {
  if (v === null || typeof v !== "object") return false;
  const d = v.draft;
  if (d === null || typeof d !== "object") return false;
  if (!(d.groupId === null || isInt(d.groupId)) || !isText(d.title) || !isText(d.date)) return false;
  if (!Array.isArray(d.receipts) || d.receipts.length === 0 || !d.receipts.every(looksLikeReceipt)) return false;
  if (!isInt(d.current) || d.current < 0 || d.current >= d.receipts.length) return false;
  const e = d.editing;
  if (!(e === undefined || e === null
        || (typeof e === "object" && isInt(e.outingId) && isInt(e.revision)))) return false;
  if (!isInt(v.step) || v.step < 1 || v.step > 5) return false;
  if (v.openedKey !== undefined && !isText(v.openedKey)) return false;
  const k = v.saveKey;
  return k === null || (k !== undefined && typeof k === "object" && isText(k.body) && isText(k.key));
}

/** {draft, step, saveKey, openedKey} from this tab's storage, or null. */
export function loadDraft(storage = defaultStorage()) {
  try {
    const raw = storage?.getItem(DRAFT_KEY);
    if (!isText(raw)) return null;
    const saved = JSON.parse(raw);
    if (!looksLikeSaved(saved)) return null;
    const { draft, step, saveKey, openedKey = null } = saved;
    return { draft, step, saveKey, openedKey };
  } catch {
    return null;
  }
}

/** Keep the draft. Returns false if storage refused (the flow still works). */
export function saveDraft(saved, storage = defaultStorage()) {
  try {
    if (!storage) return false;
    storage.setItem(DRAFT_KEY, JSON.stringify(saved));
    return true;
  } catch {
    return false;
  }
}

/** Forget the draft: after Save, or Start over. */
export function clearDraft(storage = defaultStorage()) {
  try {
    storage?.removeItem(DRAFT_KEY);
  } catch {
    // Nothing to do: the next load ignores what it can't read.
  }
}

/** Whether a saved draft belongs to this visit of the flow. editing: the
 *  {outingId, revision} being edited, or null for a new outing. A refresh keeps the
 *  router's location key, so it always does. Opening the flow again (a new key)
 *  picks it up unless a hub asked for a different group. */
export function draftFits(saved, locationKey, hubGroupId, editing = null) {
  if (saved === null) return false;
  // S-C: an edit draft belongs only to that outing, at the revision it was
  // loaded from; a new-outing visit never picks one up, nor the reverse.
  const was = saved.draft.editing ?? null;
  if (was !== null || editing !== null) {
    return was !== null && editing !== null && was.outingId === editing.outingId
      && was.revision === editing.revision;
  }
  return saved.openedKey === locationKey || hubGroupId === null || saved.draft.groupId === hubGroupId;
}

/** Worth a "picked up your draft" note: something was chosen or typed. */
export function draftHasContent(saved) {
  return saved.step > 1 || saved.draft.groupId !== null || saved.draft.title.trim() !== "";
}
