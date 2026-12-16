// A settle-up's live status (decision 54): each payment request, read from the
// runner's own database, polled once a second while it sends. Resume restarts
// the runner on the same run database: the interrupted request is retried with
// its stored token, so nobody is asked twice.

import CopySummary from "../components/CopySummary.jsx";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, useApi } from "../api.js";
import Avatar from "../components/Avatar.jsx";
import Button from "../components/Button.jsx";
import { StepFooter } from "../components/StepHeader.jsx";
import Card from "../components/Card.jsx";
import Celebration, { useCelebration } from "../components/Celebration.jsx";
import MarkPaid from "../components/MarkPaid.jsx";
import Money from "../components/Money.jsx";
import { EmptyState, ErrorMessage, Loading } from "../components/States.jsx";
import { useViewer } from "../components/Viewer.jsx";
import { headline, paymentBadge, shouldPoll } from "../settleup.js";
import { isMember, NOT_MEMBER_NOTE, paymentWords } from "../viewer.js";

const POLL_MS = 1000;

export default function SettleUpStatus() {
  const { id } = useParams();
  const { viewerId } = useViewer();
  const status = useApi(`/settle-ups/${encodeURIComponent(id)}`);
  const [resuming, setResuming] = useState(false);
  const [resumeError, setResumeError] = useState(null);
  const view = status.data;
  // Decision 104: only a member can Resume. Unknown until the group loads, so
  // a member never sees the "not in this group" note flash first.
  const groupInfo = useApi(view ? `/groups/${view.group.id}` : null);
  const member = groupInfo.data ? isMember(groupInfo.data.members, viewerId) : null;

  // Poll while sending. A new timer is set after each answer, so slow answers
  // never pile up.
  const { reload } = status;
  useEffect(() => {
    if (!shouldPoll(view)) return undefined;
    const timer = setTimeout(reload, POLL_MS);
    return () => clearTimeout(timer);
  }, [view, reload]);

  // Celebrate only a finish this page saw happen (decision 94). Coming
  // straight from Approve counts as having seen it sending; that hint is
  // cleared at once, so a refresh of a finished settle-up doesn't replay it.
  const location = useLocation();
  const navigate = useNavigate();
  const [celebration, celebrationDone] = useCelebration(view, location.state?.approved === true);
  useEffect(() => {
    if (location.state?.approved) navigate(location.pathname, { replace: true, state: null });
  }, [location, navigate]);

  const back = view
    ? <Link className="back-link" to={`/groups/${view.group.id}`}>← {view.group.name}</Link>
    : <Link className="back-link" to="/">← Your groups</Link>;

  if (!view && status.error) {
    return (
      <div className="stack">
        {back}
        {status.error === "No such settle-up" ? (
          <Card>
            <EmptyState emoji="🧭" text="We couldn't find that settle-up.">
              <Link className="btn btn-primary" to="/">See your groups</Link>
            </EmptyState>
          </Card>
        ) : (
          <ErrorMessage message={status.error} onRetry={reload} />
        )}
      </div>
    );
  }
  if (!view) return <div className="stack">{back}<Loading label="Checking on the requests…" /></div>;

  const resume = async () => {
    setResuming(true);
    setResumeError(null);
    try {
      await api(`/settle-ups/${view.id}/resume`, { method: "POST" });
    } catch (error) {
      setResumeError(error.message);
    }
    setResuming(false);
    reload();
  };
  const delivered = view.payments.filter((p) => p.status === "delivered").length;

  const canResume = view.state === "interrupted" && member === true;
  return (
    // .flow leaves room for the pinned Resume bar on a phone (decision 140).
    <div className={canResume ? "stack flow" : "stack"}>
      {back}
      {celebration === "burst" && <Celebration onDone={celebrationDone} />}
      <header className="stack-tight">
        <p className="muted small">{view.group.name} · settle-up</p>
        <h1 className={`display ${celebration === "static" ? "celebrate-pop" : ""}`}>
          {headline(view)}{celebration && " 🎉"}
        </h1>
        {view.seeded ? (
          <p className="muted">
            Sample history for the demo: these requests were never sent to the payment
            service, so they aren't in the inbox.
          </p>
        ) : view.payment_count > 0 && (
          <p className="muted">
            {delivered} of {view.payment_count} requests delivered
            {delivered > 0 && ` · ${view.paid_count} of ${view.payment_count} paid`}
          </p>
        )}
      </header>

      {status.error && <ErrorMessage message={status.error} onRetry={reload} />}

      {view.state === "interrupted" && (
        <Card className="stack-tight">
          <p>{view.message}</p>
          {resumeError && <ErrorMessage message={resumeError} />}
          {canResume && (
            // Decision 140: pinned to the bottom on a phone, within thumb reach.
            <StepFooter>
              <Button onClick={resume} disabled={resuming}>{resuming ? "Resuming…" : "Resume"}</Button>
            </StepFooter>
          )}
          {member === false && <p className="muted small" role="note">{NOT_MEMBER_NOTE}</p>}
        </Card>
      )}

      {view.payments.length > 0 && (
        <Card>
          <ul className="lines">
            {view.payments.map((p) => {
              // S-A: a delivered request someone marked paid shows as paid.
              const badge = paymentBadge(p.paid ? "paid" : p.status);
              return (
                <li key={p.position} className="line payment-line">
                  <Avatar name={p.payer.name} />
                  <span className="line-name balance-who">
                    <span>{paymentWords(p, viewerId)}</span>
                    {p.request_id !== null && view.inbox_url && (
                      <a className="small tap-link" href={view.inbox_url} target="_blank" rel="noreferrer">
                        Request #{p.request_id} in the inbox ↗
                      </a>
                    )}
                    {p.paid && (
                      <span className="muted small">
                        Marked paid by {p.paid.by.id === viewerId ? "you" : p.paid.by.name}
                      </span>
                    )}
                  </span>
                  <Money cents={p.amount_cents} />
                  <span className={`badge badge-${badge.tone}`}>
                    {badge.tone === "sending" && <span className="pulse-dot" aria-hidden="true" />}
                    {badge.label}
                  </span>
                  {p.status === "delivered" && !view.seeded && (
                    <MarkPaid settleUpId={view.id} payment={p} viewerId={viewerId} onChanged={reload} />
                  )}
                </li>
              );
            })}
          </ul>
        </Card>
      )}

      {/* S-C (decision 130): who was asked and who has paid, as text. */}
      {!view.seeded && view.payment_count > 0 && (
        <CopySummary path={`/settle-ups/${view.id}/summary`} />
      )}

      {view.inbox_url && view.payment_count > 0 && (
        <a className="btn btn-secondary" href={view.inbox_url} target="_blank" rel="noreferrer">
          Open the inbox ↗
        </a>
      )}

      <Card>
        <h2 className="heading">Outings in this settle-up</h2>
        <ul className="lines">
          {view.outings.map((o) => (
            <li key={o.id}>
              <Link className="line line-link" to={`/outings/${o.id}`}>
                <span className="line-name">
                  {o.title}{o.date && <span className="muted small"> · {o.date}</span>}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </Card>

      {view.log && (
        <Card className="next-step">
          <h2 className="heading">Demo: what the sender printed</h2>
          {view.crash_on_step && (
            <p className="muted small">Armed to crash on payment {view.crash_on_step} on its first run.</p>
          )}
          <pre className="run-log">{view.log.length ? view.log.join("\n") : "(nothing yet)"}</pre>
        </Card>
      )}
    </div>
  );
}
