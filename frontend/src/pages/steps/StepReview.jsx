// Step 5: everyone's breakdown, then Save outing. Saving never sends anything
// (decision 65); sending belongs to settle-up.

import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api.js";
import { emptyReceipt, tryApiOuting } from "../../draft.js";
import { clearDraft } from "../../draftStore.js";
import { keyForBody } from "../../settleup.js";
import Button from "../../components/Button.jsx";
import Card from "../../components/Card.jsx";
import Money from "../../components/Money.jsx";
import { PersonBreakdown, ReceiptSummary } from "../../components/OutingParts.jsx";
import StepHeader, { StepFooter } from "../../components/StepHeader.jsx";
import { ErrorMessage, Loading } from "../../components/States.jsx";

export default function StepReview({ draft, setDraft, group, goTo, saveKey, setSaveKey }) {
  const navigate = useNavigate();
  const built = useMemo(() => tryApiOuting(draft), [draft]);
  const bodyText = built.body ? JSON.stringify(built.body) : null;
  // Decision 59: one key per version of the outing. A double-click or a retry
  // sends the same key and the server returns the outing it already saved;
  // a changed draft gets a new key, so it isn't refused as a different body.
  // The key is made here, before any click, so two clicks in one tick read the
  // same one. It lives with the draft in sessionStorage (decision 89), so a
  // refresh after a lost response reuses it too.
  useEffect(() => {
    if (bodyText === null) return;
    const next = keyForBody(saveKey, JSON.parse(bodyText));
    if (next !== saveKey) setSaveKey(next);
  }, [bodyText, saveKey, setSaveKey]);
  const clientKey = saveKey !== null && saveKey.body === bodyText ? saveKey.key : null;
  const [preview, setPreview] = useState({ view: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);

  useEffect(() => {
    if (bodyText === null) return undefined;
    const controller = new AbortController();
    setPreview({ view: null, error: null });
    api(`/groups/${draft.groupId}/outings/preview`,
        { method: "POST", body: JSON.parse(bodyText), signal: controller.signal })
      .then((view) => setPreview({ view, error: null }))
      .catch((e) => e.name !== "AbortError" && setPreview({ view: null, error: e.message }));
    return () => controller.abort();
  }, [bodyText, draft.groupId, attempt]);

  // S-C: an edit saves with PUT, naming the revision it was loaded from
  // (decision 124). The same body sent twice is a no-op on the server, so it
  // needs no client_key.
  const editing = draft.editing ?? null;
  const save = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      const outing = editing
        ? await api(`/outings/${editing.outingId}`, {
          method: "PUT", body: { ...JSON.parse(bodyText), base_revision: editing.revision } })
        : await api(`/groups/${draft.groupId}/outings`,
                    { method: "POST", body: { ...JSON.parse(bodyText), client_key: clientKey } });
      clearDraft();
      navigate(`/outings/${outing.id}`, { state: { saved: editing ? "changes" : true } });
    } catch (e) {
      setSaveError(e.message);
      setSaving(false);
    }
  };
  const loadLatest = () => { clearDraft(); window.location.reload(); };
  const stale = saveError?.startsWith("Someone changed this outing");

  const edit = (i) => { setDraft((d) => ({ ...d, current: i })); goTo(2); };
  const remove = (i) => setDraft((d) => ({
    ...d, receipts: d.receipts.filter((_, j) => j !== i), current: 0,
  }));
  const addAnother = () => {
    setDraft((d) => ({
      ...d,
      receipts: [...d.receipts, emptyReceipt(d.receipts.length + 1, d.receipts[d.current].payerId)],
      current: d.receipts.length,
    }));
    goTo(2);
  };

  const { view, error } = preview;
  const many = draft.receipts.length > 1;
  return (
    <div className="stack flow">
      <StepHeader step={5} title={editing ? "Review your changes" : "Review and save"}
                  subtitle={editing ? "Nothing is sent. This just updates the outing."
                    : "Nothing is sent. This just saves the outing."} />
      {built.error && (
        <Card className="needs">
          <h2 className="heading">Receipt {built.unfinished + 1} isn't finished</h2>
          <p>{built.error}</p>
          <div className="actions">
            {many && <Button variant="text" onClick={() => remove(built.unfinished)}>Remove it</Button>}
            <Button variant="secondary" onClick={() => edit(built.unfinished)}>Finish it</Button>
          </div>
        </Card>
      )}
      {!built.error && error && <ErrorMessage message={error} onRetry={() => setAttempt((n) => n + 1)} />}
      {!built.error && !error && !view && <Loading label="Working out everyone's share…" />}
      {!built.error && view && (
        <>
          <Card className="summary">
            <p className="muted small">
              {group.data?.name}{draft.date && ` · ${draft.date}`}
            </p>
            <div className="row-between">
              <h2 className="heading">{view.title}</h2>
              <Money cents={view.total_cents} className="display" />
            </div>
          </Card>

          <h2 className="heading section-title">{many ? "Receipts" : "Receipt"}</h2>
          {view.receipts.map((r, i) => (
            <ReceiptSummary key={i} receipt={r} actions={(
              <>
                <Button variant="text" onClick={() => edit(i)}>Edit</Button>
                {many && <Button variant="text" onClick={() => remove(i)}>Remove</Button>}
              </>
            )} />
          ))}
          <Button variant="secondary" onClick={addAnother}>Add another receipt</Button>

          <h2 className="heading section-title">Everyone's share</h2>
          <PersonBreakdown people={view.people} showReceipt={many} />
        </>
      )}
      {saveError && (stale ? (
        <Card className="needs">
          <h2 className="heading">Someone changed this outing</h2>
          <p>A friend saved changes after you opened it. Load the latest, then make your change again.</p>
          <Button variant="secondary" onClick={loadLatest}>Load the latest</Button>
        </Card>
      ) : <ErrorMessage message={saveError} />)}
      <StepFooter>
        <Button variant="secondary" onClick={() => goTo(4)}>Back</Button>
        <Button onClick={save}
                disabled={!view || built.error !== null || (!editing && clientKey === null) || saving}>
          {saving ? "Saving…" : editing ? "Save changes" : "Save outing"}
        </Button>
      </StepFooter>
    </div>
  );
}
