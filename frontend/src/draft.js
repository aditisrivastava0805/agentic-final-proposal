// The add-outing flow's draft, and how it becomes an API request body.
//
// A draft keeps what people typed as text ("12.50") so inputs don't jump
// around while typing; it is parsed to integer cents only here. Nothing in
// this file adds, splits or rounds money: totals and shares come from the API.

import { centsToInput, parseDollars } from "./money.js";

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
