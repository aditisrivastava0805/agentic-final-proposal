// Step 4: tap who had each item. Each person's share so far comes from the preview API,
// and only once every item has someone (decision 67).
// S-C (decisions 127, 128): the group's saved splits are chips under each
// item's people; a tap selects exactly those people. Selection only, no money.
// Phone polish 2: Everyone and Clear in each item's header row (decision 75),
// one "Save these people" under the items (decision 127), and the share strip
// above Back/Next (decision 142), fed by the same preview as the card.

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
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
import { formatCents } from "../../money.js";
import { stripLabels, visibleCount } from "../../shareStrip.js";

const DEBOUNCE_MS = 300;
const STRIP_ROW = 44;   // px: one row of the share strip; it is always two rows tall
const CARD_HEADING = "share-card-heading";

export default function StepWhoHad({ draft, receipt, setReceipt, group, goTo }) {
  const members = group.data?.members ?? [];
  const memberIds = members.map((m) => m.id);
  const waiting = unassignedItems(receipt);
  const [tried, setTried] = useState(false);
  const saved = useApi(`/groups/${draft.groupId}/saved-splits`);
  const savedSets = saved.data ?? [];
  const picks = { members, saved: savedSets };
  // The selection changed last: the one "Save these people" offer is for it.
  const [lastPicked, setLastPicked] = useState([]);
  const shares = useLiveShares(draft, waiting.length);

  const setSharers = (rowId, sharedBy) => {
    setLastPicked(sharedBy);
    setReceipt((r) => ({
      items: r.items.map((item) => (item.rowId === rowId ? { ...item, sharedBy } : item)),
    }));
  };
  const setEven = (evenAmong) => {
    setLastPicked(evenAmong);
    setReceipt(() => ({ evenAmong }));
  };

  const next = () => {
    setTried(true);
    if (waiting.length === 0) goTo(5);
  };

  return (
    <div className="stack flow flow-with-strip">
      <StepHeader step={4} title="Who had what?" subtitle="Tap everyone who shared each one." />
      {group.error && <ErrorMessage message={group.error} onRetry={group.reload} />}
      {group.loading && !group.data && <Loading />}
      <SavedSplits saved={saved} groupId={draft.groupId} />

      {receipt.kind === "even" ? (
        <Card className={`who-item ${waiting.length && tried ? "needs" : ""}`}>
          <ItemHeader title={receipt.label} detail="split evenly" {...picks}
                      selected={receipt.evenAmong} onChange={setEven} />
          <PeoplePicker people={members} selected={receipt.evenAmong} label="Who's splitting it?"
                        onChange={setEven} />
          <SavedPicks {...picks} selected={receipt.evenAmong} onChange={setEven} />
        </Card>
      ) : (
        filledItems(receipt).map((item) => (
          <Card key={item.rowId}
                className={`who-item ${item.sharedBy.length === 0 && tried ? "needs" : ""}`}>
            <ItemHeader title={item.name} detail={<Money cents={parseDollars(item.price)} />} {...picks}
                        selected={item.sharedBy} onChange={(ids) => setSharers(item.rowId, ids)} />
            <PeoplePicker people={members} selected={item.sharedBy} label={`Who had ${item.name}?`}
                          onChange={(ids) => setSharers(item.rowId, ids)} />
            <SavedPicks {...picks} selected={item.sharedBy}
                        onChange={(ids) => setSharers(item.rowId, ids)} />
            {item.sharedBy.length === 0 && tried && <p className="field-error">Who had this?</p>}
          </Card>
        ))
      )}

      <SaveOffer members={members} memberIds={memberIds} saved={savedSets} selected={lastPicked}
                 groupId={draft.groupId} onSaved={saved.reload} />

      <LiveTotals shares={shares} waiting={waiting.length} even={receipt.kind === "even"} />

      <StepFooter above={<ShareStrip shares={shares} members={members} waiting={waiting.length}
                                     even={receipt.kind === "even"} />}>
        <Button variant="secondary" onClick={() => goTo(3)}>Back</Button>
        <Button onClick={next}>Next</Button>
      </StepFooter>
    </div>
  );
}

/** An item's name with its price (or "split evenly") under it, and Everyone /
 *  Clear on the right of the same row (decision 75). */
function ItemHeader({ title, detail, members, selected, onChange }) {
  const all = members.length > 0 && members.every((m) => selected.includes(m.id));
  return (
    <div className="row-between who-item-header">
      <div className="who-item-name">
        <h2 className="item-title">{title}</h2>
        <span className="muted small">{detail}</span>
      </div>
      <div className="quick-pick">
        <Button variant="text" disabled={all} onClick={() => onChange(members.map((m) => m.id))}>
          Everyone
        </Button>
        <Button variant="text" disabled={selected.length === 0} onClick={() => onChange([])}>
          Clear
        </Button>
      </div>
    </div>
  );
}

/** The group's saved splits as quick picks, on their own row; nothing when
 *  the group has none. */
function SavedPicks({ members, saved, selected, onChange }) {
  if (saved.length === 0) return null;
  const memberIds = members.map((m) => m.id);
  return (
    <div className="quick-pick">
      {saved.map((s) => (
        <Button key={s.id} variant="text" disabled={matchesSet(selected, s.person_ids)}
                onClick={() => onChange(s.person_ids.filter((id) => memberIds.includes(id)))}>
          {s.name}
        </Button>
      ))}
    </div>
  );
}

/** One "Save these people" offer, under the items, for the selection changed
 *  last; only when it's worth saving (decision 127). */
function SaveOffer({ members, memberIds, saved, selected, groupId, onSaved }) {
  const [naming, setNaming] = useState(false);
  const worth = splitWorthSaving(selected, memberIds, saved);
  if (!worth) return null;
  const names = members.filter((m) => selected.includes(m.id)).map((m) => m.name).join(", ");
  if (!naming) {
    return (
      <div className="save-offer">
        <Button variant="text" onClick={() => setNaming(true)}>Save these people ({names})</Button>
      </div>
    );
  }
  return (
    <SaveSplit groupId={groupId} personIds={selected}
               onDone={() => { setNaming(false); onSaved(); }} onCancel={() => setNaming(false)} />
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

/** The preview behind both the card and the strip: one debounced request
 *  once every item has someone. The shares are split.py's, from the API. */
function useLiveShares(draft, waiting) {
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

  return { built, ...state };
}

const waitingText = (waiting, even) => (even ? "Tap who's splitting it"
  : `${waiting} ${waiting === 1 ? "item still needs" : "items still need"} someone`);

function LiveTotals({ shares, waiting, even }) {
  const { built, view, error, loading } = shares;
  return (
    <Card className="live-totals" aria-live="polite">
      <h2 className="heading" id={CARD_HEADING} tabIndex={-1}>Each person's share so far</h2>
      {waiting > 0 ? (
        <p className="muted">
          {even ? "Tap who's splitting it to see the totals." : `${waitingText(waiting, false)}.`}
        </p>
      ) : built?.error ? (
        <p className="muted">Receipt {built.unfinished + 1} isn't finished yet: {built.error}</p>
      ) : error ? (
        <ErrorMessage message={error} />
      ) : !view ? (
        <Loading label="Working it out…" />
      ) : (
        <ul className={`lines ${loading ? "is-stale" : ""}`}>
          {view.people.map((p) => (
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

/** Each person's share above Back/Next (decision 142): a small avatar and the
 *  amount, in a box exactly two rows tall. Past what fits, a "…" button jumps
 *  to the full card. Before every item has someone, decision 67's count. */
function ShareStrip({ shares, members, waiting, even }) {
  const { built, view, error, loading } = shares;
  const note = waiting > 0 ? waitingText(waiting, even)
    : built?.error ? `Receipt ${built.unfinished + 1} isn't finished yet`
      : error ? "Couldn't work out the shares"
        : !view ? "Working it out…" : null;
  return (
    <div className="share-strip" aria-live="polite">
      {note !== null ? <p className="strip-note">{note}</p>
        : <StripPeople people={view.people} members={members} stale={loading} />}
    </div>
  );
}

function StripPeople({ people, members, stale }) {
  const labels = useMemo(() => stripLabels(members.length ? members : people), [members, people]);
  const box = useRef(null);
  // null: lay everyone out and measure; then show what fits (before paint).
  const [fit, setFit] = useState(null);
  const ids = people.map((p) => `${p.id}:${p.share_cents}`).join(",");
  useLayoutEffect(() => { setFit(null); }, [ids]);
  useLayoutEffect(() => {
    if (fit !== null || !box.current) return;
    const top = box.current.getBoundingClientRect().top;
    const tops = [...box.current.querySelectorAll(".strip-person")]
      .map((el) => el.getBoundingClientRect().top - top);
    setFit(visibleCount(tops, STRIP_ROW));
  }, [fit]);
  useEffect(() => {
    if (typeof ResizeObserver === "undefined" || !box.current) return undefined;
    let width = box.current.clientWidth;
    const watch = new ResizeObserver(() => {
      if (box.current && box.current.clientWidth !== width) {
        width = box.current.clientWidth;
        setFit(null);
      }
    });
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  const shown = fit === null ? people : people.slice(0, fit.shown);
  const seeAll = () => {
    const heading = document.getElementById(CARD_HEADING);
    heading?.scrollIntoView({ behavior: "smooth", block: "start" });
    heading?.focus({ preventScroll: true });
  };
  return (
    <ul className={`strip-people ${stale ? "is-stale" : ""}`} ref={box}>
      {shown.map((p) => (
        <li key={p.id} className="strip-person" aria-label={`${p.name} ${formatCents(p.share_cents)}`}>
          <Avatar name={p.name} size="xs" label={labels[p.id]} />
          <Money cents={p.share_cents} />
        </li>
      ))}
      {fit?.more && (
        <li>
          <button type="button" className="strip-more" onClick={seeAll}
                  aria-label="See everyone's share">…</button>
        </li>
      )}
    </ul>
  );
}
