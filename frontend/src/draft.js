// The add-outing flow's draft, and how it becomes an API request body.
//
// A draft keeps what people typed as text ("12.50") so inputs don't jump
// around while typing; it is parsed to integer cents only here. Nothing in
// this file adds, splits or rounds money: totals and shares come from the API.

import { centsToInput, formatCents, parseDollars } from "./money.js";

let lastRowId = 0;
const rowId = () => ++lastRowId; // stable React keys for item rows; never sent

/** After restoring a saved draft (decision 89): new rows must not reuse a
 *  restored row's id, or two rows would share a React key and an error slot. */
export function reserveRowIds(draft) {
  for (const receipt of draft.receipts) {
    for (const item of receipt.items) lastRowId = Math.max(lastRowId, item.rowId);
  }
}

export function emptyItem() {
  return { rowId: rowId(), name: "", price: "", sharedBy: [] };
}

export function emptyReceipt(number = 1, payerId = null) {
  return {
    label: number === 1 ? "Receipt" : `Receipt ${number}`,
    payerId,
    kind: "itemized",
    items: [emptyItem(), emptyItem()],
    tax: "",
    tip: "",
    total: "",
    printed: "",
    evenAmong: [],
  };
}

export function newDraft() {
  return { groupId: null, title: "", date: "", receipts: [emptyReceipt()], current: 0 };
}

const isBlankItem = (item) => item.name.trim() === "" && item.price.trim() === "";

/** The items that count: fully blank rows are ignored. */
export function filledItems(receipt) {
  return receipt.items.filter((item) => !isBlankItem(item));
}

/**
 * Check what step 2 collects. Returns { errors, amounts }: errors maps a field
 * to a message; amounts is the body for POST /api/receipt-total (decision 66),
 * or null when there are errors.
 */
export function checkReceipt(receipt) {
  const errors = {};
  const money = (field, text, { blank = undefined, min = undefined } = {}) => {
    if (text.trim() === "" && blank !== undefined) return blank;
    const cents = parseDollars(text);
    if (cents === null) errors[field] = "Enter an amount like 12.50";
    else if (min === 0 && cents < 0) errors[field] = "This can't be negative";
    else if (min === 1 && cents < 1) errors[field] = "This needs to be more than $0.00";
    return cents;
  };

  if (receipt.label.trim() === "") errors.label = "Give this receipt a name";
  if (receipt.payerId === null) errors.payer = "Who paid this bill?";
  const printed = money("printed", receipt.printed, { blank: null, min: 1 });

  let amounts;
  if (receipt.kind === "even") {
    amounts = { kind: "even", total_cents: money("total", receipt.total, { min: 1 }) };
  } else {
    const items = filledItems(receipt);
    if (items.length === 0) errors.items = "Add at least one item";
    amounts = {
      kind: "itemized",
      items: items.map((item) => {
        if (item.name.trim() === "") errors[`name-${item.rowId}`] = "What was it?";
        return { name: item.name.trim(), price_cents: money(`price-${item.rowId}`, item.price) };
      }),
      tax_cents: money("tax", receipt.tax, { blank: 0, min: 0 }),
      tip_cents: money("tip", receipt.tip, { blank: 0, min: 0 }),
    };
  }
  amounts.printed_total_cents = printed;
  return Object.keys(errors).length ? { errors, amounts: null } : { errors, amounts };
}

/** Row ids of items nobody has been tapped on yet (decision 67). */
export function unassignedItems(receipt) {
  if (receipt.kind === "even") return receipt.evenAmong.length ? [] : ["even"];
  return filledItems(receipt).filter((item) => item.sharedBy.length === 0).map((i) => i.rowId);
}

/** A complete draft receipt in the API's shape. Throws if it isn't complete. */
export function toApiReceipt(receipt) {
  const { errors, amounts } = checkReceipt(receipt);
  if (amounts === null) throw new Error(Object.values(errors)[0]);
  if (unassignedItems(receipt).length) throw new Error("Someone needs to be on every item");
  const base = { label: receipt.label.trim(), payer_id: receipt.payerId, kind: receipt.kind };
  if (receipt.kind === "even") {
    return { ...base, total_cents: amounts.total_cents,
             split_evenly_among: receipt.evenAmong,
             printed_total_cents: amounts.printed_total_cents };
  }
  const items = filledItems(receipt);
  return {
    ...base,
    items: amounts.items.map((item, i) => ({ ...item, shared_by: items[i].sharedBy })),
    tax_cents: amounts.tax_cents,
    tip_cents: amounts.tip_cents,
    printed_total_cents: amounts.printed_total_cents,
  };
}

/** The body for preview and Save outing (Save adds client_key). */
export function toApiOuting(draft) {
  const body = { title: draft.title.trim(), receipts: draft.receipts.map(toApiReceipt) };
  if (draft.date) body.date = draft.date;
  return body;
}

/** Like toApiOuting, but reports the first unfinished receipt instead of throwing. */
export function tryApiOuting(draft) {
  for (let i = 0; i < draft.receipts.length; i++) {
    try {
      toApiReceipt(draft.receipts[i]);
    } catch (error) {
      return { body: null, unfinished: i, error: error.message };
    }
  }
  return { body: toApiOuting(draft), unfinished: null, error: null };
}

/** An API receipt (a sample import) as an editable draft receipt. */
export function fromApiReceipt(api) {
  const receipt = { ...emptyReceipt(), label: api.label, payerId: api.payer_id, kind: api.kind };
  receipt.printed = api.printed_total_cents == null ? "" : centsToInput(api.printed_total_cents);
  if (api.kind === "even") {
    receipt.total = centsToInput(api.total_cents);
    receipt.evenAmong = [...api.split_evenly_among];
    receipt.items = [emptyItem()];
  } else {
    receipt.items = api.items.map((item) => ({
      rowId: rowId(), name: item.name, price: centsToInput(item.price_cents),
      sharedBy: [...item.shared_by],
    }));
    receipt.tax = centsToInput(api.tax_cents);
    receipt.tip = centsToInput(api.tip_cents);
  }
  return receipt;
}

/** S-C: a saved outing (GET /api/outings/<id>/edit) as a draft to edit. The
 *  draft remembers which outing and revision it came from (decision 124). */
export function draftFromSaved(saved) {
  return {
    groupId: saved.group_id,
    title: saved.body.title,
    date: saved.body.date ?? "",
    receipts: saved.body.receipts.map(fromApiReceipt),
    current: 0,
    editing: { outingId: saved.id, revision: saved.revision },
  };
}

// --- a scanned receipt (X3) --------------------------------------------------

const DEFAULT_LABEL = "Receipt"; // what the API says when it found no name

/** Anything here that a scan would replace? */
export function hasAmounts(receipt) {
  return filledItems(receipt).length > 0
    || [receipt.tax, receipt.tip, receipt.total, receipt.printed].some((v) => v.trim() !== "");
}

/** A scan's draft as changes to a receipt. The payer stays, nobody is on any
 *  item yet, and an amount that couldn't be read (null) is left blank. */
export function fromScan(scanned, receipt) {
  const input = (cents) => (cents === null ? "" : centsToInput(cents));
  return {
    label: scanned.label === DEFAULT_LABEL ? receipt.label : scanned.label,
    kind: "itemized",
    items: scanned.items.map((item) => ({
      rowId: rowId(), name: item.name, price: input(item.price_cents), sharedBy: [],
    })),
    tax: input(scanned.tax_cents),
    tip: input(scanned.tip_cents),
    printed: input(scanned.printed_total_cents),
  };
}

/** The scan's flags as sentences. Warnings only: nothing is corrected. */
export function scanWarnings({ draft, flags }) {
  const words = {
    total_mismatch: (f) => `What we read adds up to ${formatCents(f.computed_cents)}, but the receipt's total says ${formatCents(f.printed_cents)}. Check the prices.`,
    subtotal_mismatch: (f) => `The items come to ${formatCents(f.computed_cents)}, but the receipt's subtotal says ${formatCents(f.printed_cents)}. An item may be missing or misread.`,
    missing_total: () => "We couldn't find the total. Type it in so we can check the rest.",
    multiple_totals: () => "The receipt shows more than one total. We used the last one.",
    item_after_summary: () => "We found an item below the subtotal or total. It may be a misread tax or tip line: check the items.",
    bad_amount: () => "We couldn't read every amount. Check the prices and fill in any blanks.",
    negative_amount: () => "A tax, tip or total came out negative, so we left it blank.",
  };
  const warnings = flags.map((f) => words[f.code]?.(f) ?? "Something looks off. Check the prices.");
  // A blank tax or tip counts as $0.00 on Next, so say which one is missing.
  for (const [cents, name] of [[draft.tax_cents, "tax"], [draft.tip_cents, "tip"]]) {
    if (cents === null) warnings.push(`The ${name} is blank. Fill it in, or it counts as $0.00.`);
  }
  return [...new Set(warnings)];
}
