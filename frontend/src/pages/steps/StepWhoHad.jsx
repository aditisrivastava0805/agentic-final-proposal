// Step 4: tap who had each item. Each person's share so far comes from the preview API,
// and only once every item has someone (decision 67).
// S-C (decisions 127, 128): the group's saved splits sit next to Everyone and
// Clear; a tap selects exactly those people. Selection only, no money.

import { useEffect, useMemo, useRef, useState } from "react";
import { api, useApi } from "../../api.js";
import { filledItems, tryApiOuting, unassignedItems } from "../../draft.js";
import { parseDollars } from "../../money.js";
import Avatar from "../../components/Avatar.jsx";
import Button from "../../components/Button.jsx";
import Card from "../../components/Card.jsx";
import Money from "../../components/Money.jsx";
import { TextInput } from "../../components/Field.jsx";
import { PeoplePicker } from "../../components/PersonChip.jsx";
import StepHeader, { StepFooter } from "../../components/StepHeader.jsx";
import { ErrorMessage, Loading } from "../../components/States.jsx";
import { matchesSet, splitWorthSaving } from "../../savedSplits.js";

const DEBOUNCE_MS = 300;

export default function StepWhoHad({ draft, receipt, setReceipt, group, goTo }) {
  const members = group.data?.members ?? [];
  const waiting = unassignedItems(receipt);
  const [tried, setTried] = useState(false);
  const saved = useApi(`/groups/${draft.groupId}/saved-splits`);
  const picks = { members, saved: saved.data ?? [], onSaved: saved.reload, groupId: draft.groupId };

  const setSharers = (rowId, sharedBy) => setReceipt((r) => ({
    items: r.items.map((item) => (item.rowId === rowId ? { ...item, sharedBy } : item)),
  }));

  const next = () => {
    setTried(true);
    if (waiting.length === 0) goTo(5);
  };

  return (
    <div className="stack flow">
      <StepHeader step={4} title="Who had what?" subtitle="Tap everyone who shared each one." />
      {group.error && <ErrorMessage message={group.error} onRetry={group.reload} />}
      {group.loading && !group.data && <Loading />}
      <SavedSplits saved={saved} groupId={draft.groupId} />

      {receipt.kind === "even" ? (
        <Card className={waiting.length && tried ? "needs" : ""}>
          <div className="row-between">
            <h2 className="heading">{receipt.label}</h2>
            <span className="money">split evenly</span>
          </div>
          <PeoplePicker people={members} selected={receipt.evenAmong} label="Who's splitting it?"
                        onChange={(evenAmong) => setReceipt(() => ({ evenAmong }))} />
          <QuickPicks {...picks} selected={receipt.evenAmong}
                      onChange={(evenAmong) => setReceipt(() => ({ evenAmong }))} />
        </Card>
      ) : (
        filledItems(receipt).map((item) => (
          <Card key={item.rowId}
                className={item.sharedBy.length === 0 && tried ? "needs" : ""}>
            <div className="row-between">
              <h2 className="item-title">{item.name}</h2>
              <Money cents={parseDollars(item.price)} />
            </div>
            <PeoplePicker people={members} selected={item.sharedBy} label={`Who had ${item.name}?`}
                          onChange={(ids) => setSharers(item.rowId, ids)} />
            <QuickPicks {...picks} selected={item.sharedBy}
                        onChange={(ids) => setSharers(item.rowId, ids)} />
            {item.sharedBy.length === 0 && tried && <p className="field-error">Who had this?</p>}
          </Card>
        ))
      )}

      <LiveTotals draft={draft} waiting={waiting.length} even={receipt.kind === "even"} />

      <StepFooter>
        <Button variant="secondary" onClick={() => goTo(3)}>Back</Button>
        <Button onClick={next}>Next</Button>
      </StepFooter>
    </div>
  );
}

/** Shortcuts for shared plates: everyone, nobody, or one of the group's saved
 *  splits; and "Save these people" when the selection is a new set. */
function QuickPicks({ members, saved, onSaved, groupId, selected, onChange }) {
  const all = members.length > 0 && members.every((m) => selected.includes(m.id));
  const memberIds = members.map((m) => m.id);
  const [naming, setNaming] = useState(false);
  const worth = splitWorthSaving(selected, memberIds, saved);
  return (
    <>
      <div className="quick-pick">
        <Button variant="text" disabled={all} onClick={() => onChange(memberIds)}>
          Everyone
        </Button>
        <Button variant="text" disabled={selected.length === 0} onClick={() => onChange([])}>
          Clear
        </Button>
        {saved.map((s) => (
          <Button key={s.id} variant="text" disabled={matchesSet(selected, s.person_ids)}
                  onClick={() => onChange(s.person_ids.filter((id) => memberIds.includes(id)))}>
            {s.name}
          </Button>
        ))}
        {worth && !naming && (
          <Button variant="text" onClick={() => setNaming(true)}>Save these people</Button>
        )}
      </div>
      {naming && worth && (
        <SaveSplit groupId={groupId} personIds={selected}
                   onDone={() => { setNaming(false); onSaved(); }} onCancel={() => setNaming(false)} />
      )}
    </>
  );
}

function SaveSplit({ groupId, personIds, onDone, onCancel }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const save = async () => {
    if (name.trim() === "") return setError("Give it a name, like \"Sake crew\"");
    setBusy(true);
    setError(null);
    try {
      await api(`/groups/${groupId}/saved-splits`,
                { method: "POST", body: { name: name.trim(), person_ids: personIds } });
      onDone();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };
  return (
    <div className="save-split">
      <TextInput label="Name these people" value={name} onChange={setName} placeholder="Sake crew"
                 error={error} autoFocus />
      <Button variant="text" onClick={onCancel} disabled={busy}>Never mind</Button>
      <Button variant="secondary" onClick={save} disabled={busy}>{busy ? "Saving…" : "Save"}</Button>
    </div>
  );
}

/** The group's saved splits, with a way to remove one. Hidden when there are none. */
function SavedSplits({ saved, groupId }) {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  if (saved.error) return <ErrorMessage message={saved.error} onRetry={saved.reload} />;
  if (!saved.data || saved.data.length === 0) return null;
  const remove = async (s) => {
    setBusy(s.id);
    setError(null);
    try {
      await api(`/saved-splits/${s.id}?group_id=${groupId}`, { method: "DELETE" });
      saved.reload();
    } catch (e) {
      setError(e.message);
    }
    setBusy(null);
  };
  return (
    <Card>
      <h2 className="heading">Saved splits</h2>
      <p className="muted small">Tap one under any item to pick those people.</p>
      <ul className="lines">
        {saved.data.map((s) => (
          <li key={s.id} className="line">
            <span className="line-name">{s.name}</span>
            <Button variant="text" onClick={() => remove(s)} disabled={busy === s.id}
                    aria-label={`Remove saved split ${s.name}`}>
              {busy === s.id ? "Removing…" : "Remove"}
            </Button>
          </li>
        ))}
      </ul>
      {error && <ErrorMessage message={error} />}
    </Card>
  );
}

function LiveTotals({ draft, waiting, even }) {
  const built = useMemo(() => (waiting ? null : tryApiOuting(draft)), [draft, waiting]);
  const key = built?.body ? JSON.stringify(built.body) : null;
  const [state, setState] = useState({ view: null, error: null, loading: false });
  const latest = useRef(0);

  useEffect(() => {
    if (key === null) return undefined;
    const request = ++latest.current;
    setState((s) => ({ ...s, loading: true }));
    const timer = setTimeout(() => {
      api(`/groups/${draft.groupId}/outings/preview`, { method: "POST", body: JSON.parse(key) })
        // Only the newest request may update the totals; an older one finishing late is ignored.
        .then((view) => request === latest.current && setState({ view, error: null, loading: false }))
        .catch((e) => request === latest.current && setState({ view: null, error: e.message, loading: false }));
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [key, draft.groupId]);

  return (
    <Card className="live-totals" aria-live="polite">
      <h2 className="heading">Each person's share so far</h2>
      {waiting > 0 ? (
        <p className="muted">
          {even ? "Tap who's splitting it to see the totals."
            : `${waiting} ${waiting === 1 ? "item still needs" : "items still need"} someone.`}
        </p>
      ) : built?.error ? (
        <p className="muted">Receipt {built.unfinished + 1} isn't finished yet: {built.error}</p>
      ) : state.error ? (
        <ErrorMessage message={state.error} />
      ) : !state.view ? (
        <Loading label="Working it out…" />
      ) : (
        <ul className={`lines ${state.loading ? "is-stale" : ""}`}>
          {state.view.people.map((p) => (
            <li key={p.id} className="line">
              <span className="line-name person-name"><Avatar name={p.name} /> {p.name}</span>
              <Money cents={p.share_cents} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
