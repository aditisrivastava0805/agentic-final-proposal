// Approve a settle-up: the payment requests that will be sent and the outings
// they cover. Nothing is sent until Approve. The client_key (decision 51)
// makes a double-click or a retried request create one settle-up.

import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, useApi } from "../api.js";
import Avatar from "../components/Avatar.jsx";
import Button from "../components/Button.jsx";
import { StepFooter } from "../components/StepHeader.jsx";
import Card from "../components/Card.jsx";
import Money from "../components/Money.jsx";
import { EmptyState, ErrorMessage, Loading } from "../components/States.jsx";
import { NotMemberNote, useViewer } from "../components/Viewer.jsx";
import { keyForBody } from "../settleup.js";
import { isMember, paymentWords } from "../viewer.js";

export default function SettleUp() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { viewerId } = useViewer();
  const group = useApi(`/groups/${encodeURIComponent(id)}`);
  const balances = useApi(`/groups/${encodeURIComponent(id)}/balances`);
  const config = useApi("/config");
  const [crashOn, setCrashOn] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState(null);
  // A ref, not state: two clicks before a re-render must see the same key.
  const keyed = useRef(null);
  const sending = useRef(false);

  const back = <Link className="back-link" to={`/groups/${encodeURIComponent(id)}`}>← Back to the group</Link>;
  const loadError = group.error || balances.error || config.error;
  const reloadAll = () => { group.reload(); balances.reload(); setSubmitError(null); };
  if (loadError === "No such group") {
    return (
      <div className="stack">
        <Link className="back-link" to="/">← Your groups</Link>
        <Card>
          <EmptyState emoji="🧭" text="We couldn't find that group.">
            <Button onClick={() => navigate("/")}>See your groups</Button>
          </EmptyState>
        </Card>
      </div>
    );
  }
  if (loadError) {
    return <div className="stack">{back}<ErrorMessage message={loadError} onRetry={reloadAll} /></div>;
  }
  if (!group.data || !balances.data || !config.data) {
    return <div className="stack">{back}<Loading label="Getting the payments ready…" /></div>;
  }

  const g = group.data;
  const b = balances.data;
  const open = g.outings.filter((o) => o.status === "open");

  if (b.unfinished_settle_up) {
    return (
      <div className="stack">
        {back}
        <Card>
          <EmptyState emoji="📨" text="This group already has a settle-up on the way. Finish it first.">
            <Link className="btn btn-primary" to={`/settle-ups/${b.unfinished_settle_up.id}`}>
              See the settle-up
            </Link>
          </EmptyState>
        </Card>
      </div>
    );
  }
  if (open.length === 0) {
    return (
      <div className="stack">
        {back}
        <Card>
          <EmptyState emoji={g.outings.length === 0 ? "🍣" : "📨"}
                      text={g.outings.length === 0
                        ? "Nothing to settle yet: this group has no outings."
                        : "Nothing to settle: every outing is already in a settle-up."}>
            <Link className="btn btn-primary" to={`/groups/${g.id}`}>Back to the group</Link>
          </EmptyState>
        </Card>
      </div>
    );
  }

  if (!isMember(g.members, viewerId)) {
    return <div className="stack">{back}<NotMemberNote /></div>;
  }

  const count = b.payments.length;
  const approve = async () => {
    if (sending.current) return;
    // Decision 125: the revision of each outing this preview was computed from,
    // so an edit made since then is refused ("Review again") instead of locked in.
    const revisions = b.open_outing_revisions;
    const body = revisions
      ? { outing_ids: Object.keys(revisions).map(Number), outing_revisions: revisions }
      : { outing_ids: open.map((o) => o.id) };
    if (crashOn !== null) body.crash_on_step = crashOn;
    // Same body, same key: a retry after a lost answer finds the first settle-up.
    const next = keyForBody(keyed.current, body);
    keyed.current = next;
    sending.current = true;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const settleUp = await api(`/groups/${g.id}/settle-ups`, {
        method: "POST", body: { client_key: next.key, ...body },
      });
      // The status page celebrates even if sending finishes before its first read.
      navigate(`/settle-ups/${settleUp.id}`, { state: { approved: true } });
    } catch (error) {
      setSubmitError(error.message);
      sending.current = false;
      setSubmitting(false);
    }
  };
  const stale = submitError?.startsWith("The outings changed");

  return (
    // .flow leaves room for the pinned Approve bar on a phone (decision 140).
    <div className="stack flow">
      {back}
      <header className="stack-tight">
        <p className="muted small">{g.name}</p>
        <h1 className="display">Settle up</h1>
      </header>

      <Card>
        <h2 className="heading">
          {count === 0 ? "Nobody needs to pay anyone" : `${count} ${count === 1 ? "request" : "requests"} to send`}
        </h2>
        {count === 0 ? (
          <p className="muted">These outings already even out. Approving marks them settled.</p>
        ) : (
          <>
            <p className="muted">Each person gets one request in their inbox. Nothing is sent until you approve.</p>
            <ul className="lines">
              {b.payments.map((p) => (
                <li key={`${p.payer.id}-${p.payee.id}`} className="line">
                  <Avatar name={p.payer.name} />
                  <span className="line-name">{paymentWords(p, viewerId)}</span>
                  <Money cents={p.amount_cents} />
                </li>
              ))}
            </ul>
          </>
        )}
      </Card>

      <Card>
        <h2 className="heading">Covers {open.length} {open.length === 1 ? "outing" : "outings"}</h2>
        <ul className="lines">
          {open.map((o) => (
            <li key={o.id} className="line">
              <span className="line-name">
                {o.title}{o.date && <span className="muted small"> · {o.date}</span>}
              </span>
              <Money cents={o.total_cents} />
            </li>
          ))}
        </ul>
        <p className="muted small">Once approved, these outings are locked and can't be changed.</p>
      </Card>

      {config.data.demo && count > 0 && (
        <Card className="next-step">
          <h2 className="heading">Demo: crash on a payment</h2>
          <p className="muted small">
            The sender stops right after the payment service records this request, before it
            writes that down. Resume then retries with the same token.
          </p>
          <div className="segmented" role="radiogroup" aria-label="Crash on payment">
            {[null, ...b.payments.map((_, i) => i + 1)].map((k) => (
              <button
                key={k ?? "off"} type="button" role="radio" aria-checked={crashOn === k}
                className={`chip ${crashOn === k ? "chip-selected" : ""}`}
                onClick={() => setCrashOn(k)}
              >
                {k === null ? "Off" : k}
              </button>
            ))}
          </div>
        </Card>
      )}

      {submitError && (
        <ErrorMessage message={submitError} onRetry={stale ? reloadAll : undefined} />
      )}
      {/* Decision 140: pinned to the bottom on a phone, within thumb reach. */}
      <StepFooter>
        <Button onClick={approve} disabled={submitting}>
          {submitting ? "Approving…" : count === 0 ? "Approve" : "Approve and send"}
        </Button>
      </StepFooter>
    </div>
  );
}
