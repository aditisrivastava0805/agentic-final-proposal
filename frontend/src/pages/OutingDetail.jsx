// One saved outing: receipts, everyone's share, and what comes next.

import { useCallback, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useApi } from "../api.js";
import { AvatarStack } from "../components/Avatar.jsx";
import Button from "../components/Button.jsx";
import Card from "../components/Card.jsx";
import Money from "../components/Money.jsx";
import { PersonBreakdown, ReceiptSummary } from "../components/OutingParts.jsx";
import { EmptyState, ErrorMessage, Loading, Toast } from "../components/States.jsx";

export default function OutingDetail() {
  const { id } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const outing = useApi(`/outings/${encodeURIComponent(id)}`);
  const [toast, setToast] = useState(location.state?.saved ? "Outing saved!" : null);
  const dismiss = useCallback(() => {
    setToast(null);
    // Forget the "just saved" flag so a refresh doesn't show the toast again.
    navigate(location.pathname, { replace: true, state: null });
  }, [navigate, location.pathname]);

  const group = outing.data?.group;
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

      <NextStep groupId={o.group.id} />

      <h2 className="heading section-title">{many ? "Receipts" : "Receipt"}</h2>
      {o.receipts.map((r, i) => <ReceiptSummary key={i} receipt={r} />)}

      <h2 className="heading section-title">Everyone's share</h2>
      <PersonBreakdown people={o.people} showReceipt={many} />

      {toast && <Toast message={toast} onDone={dismiss} />}
    </div>
  );
}

/** Decision 73: the flow doesn't dead-end at Save. The group hub shows the
 *  netted balances; sending (Settle up) arrives in W3. */
function NextStep({ groupId }) {
  return (
    <Card className="next-step">
      <h2 className="heading">Next: settle up with the group</h2>
      <p className="muted">
        Settling up nets this outing with the group's other outings, so everyone sends the
        fewest payments.
      </p>
      <Link className="btn btn-secondary" to={`/groups/${groupId}`}>See group balances</Link>
    </Card>
  );
}
