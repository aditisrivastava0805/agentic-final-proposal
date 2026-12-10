// One saved outing: receipts, everyone's share, and what comes next.
// S-C: a member can edit or delete it while it's open (decisions 123, 126).

import { useCallback, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, useApi } from "../api.js";
import { AvatarStack } from "../components/Avatar.jsx";
import Button from "../components/Button.jsx";
import Card from "../components/Card.jsx";
import Money from "../components/Money.jsx";
import { PersonBreakdown, ReceiptSummary } from "../components/OutingParts.jsx";
import { EmptyState, ErrorMessage, Loading, Toast } from "../components/States.jsx";
import { useViewer } from "../components/Viewer.jsx";
import { isMember } from "../viewer.js";

export default function OutingDetail() {
  const { id } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const outing = useApi(`/outings/${encodeURIComponent(id)}`);
  const { viewerId } = useViewer();
  const saved = location.state?.saved;
  const [toast, setToast] = useState(
    saved === "changes" ? "Changes saved!" : saved ? "Outing saved!" : null);
  const dismiss = useCallback(() => {
    setToast(null);
    // Forget the "just saved" flag so a refresh doesn't show the toast again.
    navigate(location.pathname, { replace: true, state: null });
  }, [navigate, location.pathname]);

  const group = outing.data?.group;
  // Only members see Edit and Delete (decision 104); the API checks again.
  const members = useApi(group ? `/groups/${group.id}` : null);
  const member = isMember(members.data?.members ?? [], viewerId);
  const back = group
    ? <Link className="back-link" to={`/groups/${group.id}`}>← {group.name}</Link>
    : <Link className="back-link" to="/">← Your groups</Link>;

  if (outing.loading) return <div className="stack">{back}<Loading label="Loading the outing…" /></div>;
  if (outing.error) {
    const missing = outing.error === "No such outing";
    return (
      <div className="stack">
        {back}
        {missing ? (
          <Card>
            <EmptyState emoji="🧾" text="We couldn't find that outing.">
              <Button onClick={() => navigate("/")}>See your groups</Button>
            </EmptyState>
          </Card>
        ) : (
          <ErrorMessage message={outing.error} onRetry={outing.reload} />
        )}
      </div>
    );
  }

  const o = outing.data;
  const many = o.receipts.length > 1;
  return (
    <div className="stack">
      {back}
      <header className="stack-tight">
        <p className="muted small">{o.group.name}{o.date && ` · ${o.date}`}</p>
        <h1 className="display">{o.title}</h1>
        <div className="row-between">
          <AvatarStack people={o.people} />
          <Money cents={o.total_cents} className="display" />
        </div>
      </header>

      {o.status === "open" && member && <EditOrDelete outing={o} />}

      <NextStep outing={o} />

      <h2 className="heading section-title">{many ? "Receipts" : "Receipt"}</h2>
      {o.receipts.map((r, i) => <ReceiptSummary key={i} receipt={r} />)}

      <h2 className="heading section-title">Everyone's share</h2>
      <PersonBreakdown people={o.people} showReceipt={many}
                       locked={o.settle_up && { settleUp: o.settle_up, settled: o.status === "settled" }} />

      {toast && <Toast message={toast} onDone={dismiss} />}
    </div>
  );
}

/** What happens next for this outing (decisions 73, 81): settle it up with
 *  the group, or see the settle-up it's part of. Locked once approved. */
function NextStep({ outing }) {
  if (outing.settle_up) {
    const settled = outing.status === "settled";
    // Decision 112: once every request in its settle-up is marked paid.
    const paid = settled && outing.settle_up.all_paid;
    return (
      <Card className="next-step">
        <h2 className="heading">
          {paid ? "Everyone's paid" : settled ? "Everyone's been asked" : "Sending requests"}
        </h2>
        <p className="muted">
          {paid
            ? "Every request in this settle-up was marked paid. This outing is locked."
            : settled
              ? "Waiting on payments: paying happens outside the app. This outing is locked."
              : "This outing is part of a settle-up that's still sending. It's locked now."}
        </p>
        <p className="muted small">
          Requests were netted with the group's other outings in this settle-up, so they
          aren't the same as the shares below.
        </p>
        <Link className="btn btn-secondary" to={`/settle-ups/${outing.settle_up.id}`}>
          See the settle-up
        </Link>
      </Card>
    );
  }
  return (
    <Card className="next-step">
      <h2 className="heading">Next: settle up with the group</h2>
      <p className="muted">
        Settling up nets this outing with the group's other outings, so everyone sends the
        fewest payments.
      </p>
      <Link className="btn btn-secondary" to={`/groups/${outing.group.id}`}>See group balances</Link>
    </Card>
  );
}

/** S-C: Edit opens the add-outing flow on this outing; Delete asks first,
 *  then soft-deletes it (decision 126) and goes back to the group. */
function EditOrDelete({ outing }) {
  const navigate = useNavigate();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/outings/${outing.id}`, { method: "DELETE" });
      navigate(`/groups/${outing.group.id}`, { state: { deleted: outing.title } });
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  if (asking) {
    return (
      <Card className="needs">
        <h2 className="heading">Delete {outing.title}?</h2>
        <p>It leaves the group's balances. Nothing was sent for it, so nobody is notified.</p>
        {error && <ErrorMessage message={error} />}
        <div className="actions">
          <Button variant="text" onClick={() => setAsking(false)} disabled={busy}>Keep it</Button>
          <Button variant="secondary" onClick={remove} disabled={busy}>
            {busy ? "Deleting…" : "Delete outing"}
          </Button>
        </div>
      </Card>
    );
  }
  return (
    <div className="actions">
      <Button variant="text" onClick={() => setAsking(true)}>Delete</Button>
      <Button variant="secondary" onClick={() => navigate(`/outings/${outing.id}/edit`)}>Edit</Button>
    </div>
  );
}
