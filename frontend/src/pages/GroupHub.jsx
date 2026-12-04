// Group hub: running balances across the group's open outings, the fewest
// payments that would settle them (decisions 49, 50), any settle-up still on
// its way, and the outings list.
// Every amount comes from the API; this page only formats and orders them.

import { Link, useNavigate, useParams } from "react-router-dom";
import { useApi } from "../api.js";
import Avatar, { AvatarStack } from "../components/Avatar.jsx";
import BalanceBadge, { BigBalance } from "../components/BalanceBadge.jsx";
import Button from "../components/Button.jsx";
import Card from "../components/Card.jsx";
import InsightsPanel from "../components/InsightsPanel.jsx";
import Money from "../components/Money.jsx";
import { EmptyState, ErrorMessage, Loading } from "../components/States.jsx";
import { NotMemberNote, useViewer } from "../components/Viewer.jsx";
import { nothingOpenWords, outingStatusBadge } from "../settleup.js";
import { isMember, paymentWords } from "../viewer.js";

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
  // Decision 104: only members can change the group; everyone can read it.
  const member = isMember(g.members, viewerId);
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
        {member && <Button onClick={add}>Add an outing</Button>}
      </header>

      {!member && <NotMemberNote />}

      {b.unfinished_settle_up && <SettlingCard settleUp={b.unfinished_settle_up} member={member} />}

      {g.outings.length === 0 ? (
        <Card>
          <EmptyState emoji="🍣" text="No outings yet. Add your first one!" />
        </Card>
      ) : b.unsettled_outing_count === 0 ? (
        // Only once nothing is still being sent (decision 81), and "All square"
        // only if no requests went out (decision 87).
        !b.unfinished_settle_up && <NothingOpen settleUps={b.settle_ups} />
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
          <SettlePreview balances={b} viewerId={viewerId} member={member}
            onSettle={b.unfinished_settle_up ? null : () => navigate(`/groups/${g.id}/settle-up`)} />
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
              {g.outings.map((o) => {
                const badge = outingStatusBadge(o.status);
                return (
                  <li key={o.id}>
                    <Link className="line line-link" to={`/outings/${o.id}`}>
                      <span className="line-name">
                        {o.title}
                        {o.date && <span className="muted small"> · {o.date}</span>}
                      </span>
                      {badge && <span className={`badge badge-${badge.tone}`}>{badge.label}</span>}
                      <Money cents={o.total_cents} />
                    </Link>
                  </li>
                );
              })}
            </ul>
          </Card>
        </>
      )}

      <PastSettleUps settleUps={b.settle_ups.filter((s) => s.state === "completed")} />

      <InsightsPanel groupId={g.id} outingCount={g.outings.length} />
    </div>
  );
}

/** Every outing is in a finished settle-up. Requests sent isn't money paid. */
function NothingOpen({ settleUps }) {
  const sent = settleUps.filter((s) => s.state === "completed")
    .reduce((n, s) => n + s.payment_count, 0);   // a count of requests, not money
  const words = nothingOpenWords(sent);
  return (
    <Card>
      <EmptyState emoji={sent === 0 ? "🎉" : "📨"} text={words.title}>
        <p className="muted">{words.text}</p>
      </EmptyState>
    </Card>
  );
}

/** A settle-up that hasn't finished: still sending, or stopped and waiting for Resume. */
function SettlingCard({ settleUp, member }) {
  const sending = settleUp.state === "sending";
  return (
    <Card className="stack-tight">
      <div className="row-between">
        <h2 className="heading">{sending ? "Sending requests…" : "Sending stopped"}</h2>
        <span className={`badge badge-${sending ? "sending" : "failed"}`}>
          {sending && <span className="pulse-dot" aria-hidden="true" />}
          {sending ? "Sending" : "Needs Resume"}
        </span>
      </div>
      <p className="muted">
        {sending
          ? `Asking everyone for their share: ${settleUp.payment_count} ${settleUp.payment_count === 1 ? "request" : "requests"}.`
          : "Some requests haven't been confirmed yet. Resume finishes sending, and nobody is asked twice."}
      </p>
      {/* Secondary: "Add an outing" is this page's one primary button (DESIGN.md). */}
      <Link className="btn btn-secondary" to={`/settle-ups/${settleUp.id}`}>
        {sending || !member ? "Watch it send" : "Resume"}
      </Link>
    </Card>
  );
}

function PastSettleUps({ settleUps }) {
  if (settleUps.length === 0) return null;
  return (
    <>
      <h2 className="heading section-title">Past settle-ups</h2>
      <Card>
        <ul className="lines">
          {settleUps.map((s) => (
            <li key={s.id}>
              <Link className="line line-link" to={`/settle-ups/${s.id}`}>
                <span className="line-name">
                  {s.seeded ? "Sample settle-up" : "Requests sent"}
                  <span className="muted small">
                    {" · "}{new Date(s.completed_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
                  </span>
                </span>
                {s.seeded && <span className="badge badge-settled">sample</span>}
                <span className="muted small">
                  {s.payment_count} {s.payment_count === 1 ? "request" : "requests"}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function SettlePreview({ balances: b, viewerId, member, onSettle }) {
  const count = b.payments.length;
  const separately = b.payments_if_settled_separately_count;
  return (
    <Card className="next-step">
      <h2 className="heading">If you settled up now</h2>
      {count === 0 ? (
        <p>These outings even out 🎉 Settling up just marks them settled.</p>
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
      {/* Decision 104: only members settle up; the note above says why. */}
      {member && (
        <>
          <Button variant="secondary" onClick={onSettle ?? undefined} disabled={!onSettle}>Settle up</Button>
          {!onSettle && (
            <p className="muted small">You can settle these once the settle-up above has finished.</p>
          )}
        </>
      )}
    </Card>
  );
}
