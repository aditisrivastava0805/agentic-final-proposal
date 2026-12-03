// Group hub: running balances across the group's unsettled outings, the fewest
// payments that would settle them (decisions 49, 50), and the outings list.
// Every amount comes from the API; this page only formats and orders them.

import { Link, useNavigate, useParams } from "react-router-dom";
import { useApi } from "../api.js";
import Avatar, { AvatarStack } from "../components/Avatar.jsx";
import BalanceBadge, { BigBalance } from "../components/BalanceBadge.jsx";
import Button from "../components/Button.jsx";
import Card from "../components/Card.jsx";
import Money from "../components/Money.jsx";
import { EmptyState, ErrorMessage, Loading } from "../components/States.jsx";
import { useViewer } from "../components/Viewer.jsx";
import { paymentWords } from "../viewer.js";

export default function GroupHub() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { viewerId } = useViewer();
  const group = useApi(`/groups/${encodeURIComponent(id)}`);
  const balances = useApi(`/groups/${encodeURIComponent(id)}/balances`);
  const back = <Link className="back-link" to="/">← Your groups</Link>;

  const error = group.error || balances.error;
  if (error) {
    return (
      <div className="stack">
        {back}
        {error === "No such group" ? (
          <Card>
            <EmptyState emoji="🧭" text="We couldn't find that group.">
              <Button onClick={() => navigate("/")}>See your groups</Button>
            </EmptyState>
          </Card>
        ) : (
          <ErrorMessage message={error} onRetry={() => { group.reload(); balances.reload(); }} />
        )}
      </div>
    );
  }
  if (!group.data || !balances.data) {
    return <div className="stack">{back}<Loading label="Loading the group…" /></div>;
  }

  const g = group.data;
  const b = balances.data;
  const add = () => navigate("/outings/new", { state: { groupId: g.id } });
  const me = b.people.find((p) => p.id === viewerId);
  // You first, then everyone else by name (the API already sorts by name).
  const people = me ? [me, ...b.people.filter((p) => p !== me)] : b.people;

  return (
    <div className="stack">
      {back}
      <header className="page-header">
        <div className="stack-tight">
          <h1 className="display">{g.name}</h1>
          <AvatarStack people={g.members} />
        </div>
        <Button onClick={add}>Add an outing</Button>
      </header>

      {b.unsettled_outing_count === 0 ? (
        <Card>
          <EmptyState emoji="🍣" text="No outings yet. Add your first one!" />
        </Card>
      ) : (
        <>
          {me && (
            <Card>
              <BigBalance cents={me.balance_cents} />
              <p className="muted small">
                Across {b.unsettled_outing_count} unsettled{" "}
                {b.unsettled_outing_count === 1 ? "outing" : "outings"}
              </p>
            </Card>
          )}
          <SettlePreview balances={b} viewerId={viewerId} />
          <h2 className="heading section-title">Everyone's balance</h2>
          <Card>
            <ul className="lines">
              {people.map((p) => (
                <li key={p.id} className="line">
                  <Avatar name={p.name} />
                  <span className="line-name balance-who">
                    <span className="person-name">
                      {p.name}{p.id === viewerId && <span className="muted small"> (you)</span>}
                    </span>
                    <span className="muted small">
                      share <Money cents={p.share_cents} /> · paid <Money cents={p.paid_cents} />
                    </span>
                  </span>
                  <BalanceBadge cents={p.balance_cents} you={p.id === viewerId} />
                </li>
              ))}
            </ul>
          </Card>
        </>
      )}

      {g.outings.length > 0 && (
        <>
          <h2 className="heading section-title">Outings</h2>
          <Card>
            <ul className="lines">
              {g.outings.map((o) => (
                <li key={o.id}>
                  <Link className="line line-link" to={`/outings/${o.id}`}>
                    <span className="line-name">
                      {o.title}
                      {o.date && <span className="muted small"> · {o.date}</span>}
                    </span>
                    <Money cents={o.total_cents} />
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
        </>
      )}
    </div>
  );
}

function SettlePreview({ balances: b, viewerId }) {
  const count = b.payments.length;
  const separately = b.payments_if_settled_separately_count;
  return (
    <Card className="next-step">
      <div className="row-between">
        <h2 className="heading">If you settled up now</h2>
        <span className="badge badge-soon">Coming soon</span>
      </div>
      {count === 0 ? (
        <p>Everyone's all square 🎉 Nothing to send.</p>
      ) : (
        <>
          <p className="muted">
            {count} {count === 1 ? "payment" : "payments"} settle everything
            {separately > count && ` (instead of ${separately} if each outing were settled on its own)`}.
          </p>
          <ul className="lines">
            {b.payments.map((p) => (
              <li key={`${p.payer.id}-${p.payee.id}`} className="line">
                <Avatar name={p.payer.name} />
                <span className="line-name">{paymentWords(p, viewerId)}</span>
                <Money cents={p.amount_cents} />
              </li>
            ))}
          </ul>
          <p className="muted small">
            Shares are rounded once across all these outings, so they can differ by a cent
            from each outing's own totals.
          </p>
        </>
      )}
      <Button variant="secondary" disabled>Settle up</Button>
    </Card>
  );
}
