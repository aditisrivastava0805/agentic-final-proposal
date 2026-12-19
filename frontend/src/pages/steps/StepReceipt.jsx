// Step 2: type the receipt, scan a photo of it (X3), or import a sample (one of
// the hand-checked fixtures).

import { useState } from "react";
import { api, useApi } from "../../api.js";
import { checkReceipt, emptyItem, fromApiReceipt, hasAmounts } from "../../draft.js";
import Button from "../../components/Button.jsx";
import Card from "../../components/Card.jsx";
import { TextInput } from "../../components/Field.jsx";
import MoneyInput from "../../components/MoneyInput.jsx";
import ScanReceipt from "../../components/ScanReceipt.jsx";
import { PeoplePicker } from "../../components/PersonChip.jsx";
import StepHeader, { StepFooter } from "../../components/StepHeader.jsx";
import { ErrorMessage, Loading } from "../../components/States.jsx";

export default function StepReceipt({ draft, setDraft, receipt, setReceipt, group, goTo }) {
  // Errors show after the first Next, then update as the fields change.
  const [tried, setTried] = useState(false);
  const found = checkReceipt(receipt).errors;
  const errors = tried ? found : {};
  const [imported, setImported] = useState(null);
  const members = group.data?.members ?? [];
  const many = draft.receipts.length > 1;

  const setItem = (rowId, change) => setReceipt((r) => ({
    items: r.items.map((item) => (item.rowId === rowId ? { ...item, ...change } : item)),
  }));

  const next = () => {
    setTried(true);
    if (Object.keys(found).length === 0) goTo(3);
  };

  const importSample = (sample, count) => {
    setDraft((d) => ({ ...d, receipts: sample.receipts.map(fromApiReceipt), current: 0 }));
    setTried(false);
    setImported(count === 1 ? "Imported the receipt. Check it over, then tap Next."
      : `Imported ${count} receipts. This is the first; you'll see them all on review.`);
  };

  return (
    <div className="stack flow">
      <StepHeader step={2} title="Add the receipt"
                  subtitle={many ? `Receipt ${draft.current + 1} of ${draft.receipts.length}` : null} />

      <ScanReceipt receipt={receipt} setReceipt={setReceipt}
                   onScanned={() => { setTried(false); setImported(null); }} />
      {/* An import replaces every receipt in the draft, so it's offered only
          while none has amounts (a fix: receipt 2 used to offer it and would
          have wiped receipt 1). */}
      {!draft.receipts.some(hasAmounts) && (
        <SampleImport groupId={draft.groupId} onImport={importSample} />
      )}
      {imported && <p className="check check-ok" role="status">{imported}</p>}

      <Card>
        <TextInput label="What's this receipt?" value={receipt.label} error={errors.label}
                   onChange={(label) => setReceipt(() => ({ label }))} />
        <p className="field-label">Who paid?</p>
        {group.loading && <Loading />}
        {group.error && <ErrorMessage message={group.error} onRetry={group.reload} />}
        <PeoplePicker people={members} selected={receipt.payerId} multiple={false} label="Who paid?"
                      onChange={(payerId) => setReceipt(() => ({ payerId }))} />
        {errors.payer && <p className="field-error">{errors.payer}</p>}
      </Card>

      <Card>
        <div className="segmented" role="radiogroup" aria-label="How to split">
          {[["itemized", "Itemized"], ["even", "Split evenly"]].map(([kind, text]) => (
            <button key={kind} type="button" role="radio" aria-checked={receipt.kind === kind}
                    className={`chip ${receipt.kind === kind ? "chip-selected" : ""}`}
                    onClick={() => setReceipt(() => ({ kind }))}>
              {text}
            </button>
          ))}
        </div>

        {receipt.kind === "itemized" ? (
          <>
            <ul className="item-rows">
              {receipt.items.map((item, i) => (
                <li key={item.rowId}>
                  <div className="item-row">
                    <input className="input" aria-label={`Item ${i + 1} name`} placeholder="Item"
                           value={item.name} aria-invalid={errors[`name-${item.rowId}`] ? true : undefined}
                           onChange={(e) => setItem(item.rowId, { name: e.target.value })} />
                    <div className="money-input item-price">
                      <span className="money-input-sign" aria-hidden="true">$</span>
                      <input className="input money" inputMode="decimal" placeholder="0.00"
                             aria-label={`Item ${i + 1} price`} value={item.price}
                             aria-invalid={errors[`price-${item.rowId}`] ? true : undefined}
                             onChange={(e) => setItem(item.rowId, { price: e.target.value })} />
                    </div>
                    <button type="button" className="icon-btn" aria-label={`Remove item ${i + 1}`}
                            onClick={() => setReceipt((r) => ({
                              items: r.items.filter((x) => x.rowId !== item.rowId),
                            }))}>
                      ×
                    </button>
                  </div>
                  {(errors[`name-${item.rowId}`] || errors[`price-${item.rowId}`]) && (
                    <p className="field-error">
                      {errors[`name-${item.rowId}`] ?? errors[`price-${item.rowId}`]}
                    </p>
                  )}
                </li>
              ))}
            </ul>
            {errors.items && <p className="field-error">{errors.items}</p>}
            <Button variant="text" onClick={() => setReceipt((r) => ({ items: [...r.items, emptyItem()] }))}>
              + Add item
            </Button>
            <p className="field-helper">For a discount, type a minus price, like -5.00.</p>
            <div className="two-up">
              <MoneyInput label="Tax" value={receipt.tax} error={errors.tax}
                          onChange={(tax) => setReceipt(() => ({ tax }))} />
              <MoneyInput label="Tip" value={receipt.tip} error={errors.tip}
                          onChange={(tip) => setReceipt(() => ({ tip }))} />
            </div>
            <MoneyInput label="Total printed on the receipt" optional value={receipt.printed}
                        error={errors.printed} helper="We'll check that it all adds up."
                        onChange={(printed) => setReceipt(() => ({ printed }))} />
          </>
        ) : (
          <MoneyInput label="Total" value={receipt.total} error={errors.total}
                      onChange={(total) => setReceipt(() => ({ total }))} />
        )}
      </Card>

      <StepFooter>
        <Button variant="secondary" onClick={() => goTo(draft.receipts.length > 1 ? 5 : 1)}>Back</Button>
        <Button onClick={next}>Next</Button>
      </StepFooter>
    </div>
  );
}

function SampleImport({ groupId, onImport }) {
  const [open, setOpen] = useState(false);
  const samples = useApi(open ? "/samples" : null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);

  const choose = async (sample) => {
    setBusy(sample.key);
    setError(null);
    try {
      const data = await api(`/samples/${encodeURIComponent(sample.key)}?group_id=${groupId}`);
      onImport(data, sample.receipt_count);
      setOpen(false);
    } catch (e) {
      setError(e.message);
    }
    setBusy(null);
  };

  if (!open) {
    return <Button variant="text" onClick={() => setOpen(true)}>Import a sample receipt</Button>;
  }
  return (
    <Card>
      <div className="row-between">
        <h2 className="heading">Sample receipts</h2>
        <Button variant="text" onClick={() => setOpen(false)}>Close</Button>
      </div>
      {samples.loading && <Loading label="Loading samples…" />}
      {samples.error && <ErrorMessage message={samples.error} onRetry={samples.reload} />}
      {samples.data?.length === 0 && <p className="muted">No sample receipts found.</p>}
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="options">
        {samples.data?.map((s) => (
          <button key={s.key} type="button" className="option" disabled={busy !== null}
                  onClick={() => choose(s)}>
            <span className="option-title">{humanize(s.key)}</span>
            <span className="muted small">
              {s.receipt_count} {s.receipt_count === 1 ? "receipt" : "receipts"} · {s.people.join(", ")}
            </span>
          </button>
        ))}
      </div>
    </Card>
  );
}

const humanize = (key) => key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, " ");
