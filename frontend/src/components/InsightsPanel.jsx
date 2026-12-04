// Group insights (X1): a collapsed card on the group hub. Opening it fetches
// GET /api/groups/<id>/insights once; everything shown is computed in Python
// (insights.py from split.py's shares) and only formatted here.

import { useState } from "react";
import { useApi } from "../api.js";
import { awardsNote, plural, savingText, shortDate, tipText } from "../insights.js";
import AwardCard from "./AwardCard.jsx";
import Avatar from "./Avatar.jsx";
import Card from "./Card.jsx";
import Money from "./Money.jsx";
import { ErrorMessage, Loading } from "./States.jsx";

export default function InsightsPanel({ groupId, outingCount }) {
  const [open, setOpen] = useState(false);
  const [opened, setOpened] = useState(false);   // fetch on first open, keep afterwards
  const insights = useApi(opened ? `/groups/${encodeURIComponent(groupId)}/insights` : null);
  if (outingCount === 0) return null;

  const toggle = () => {
    setOpen((o) => !o);
    setOpened(true);
  };

  return (
    <Card className="insights">
      <button type="button" className="insights-toggle" aria-expanded={open}
        aria-controls="insights-body" onClick={toggle}>
        <span className="heading">Group insights ✨</span>
        <span className="insights-chevron" aria-hidden="true">{open ? "▴" : "▾"}</span>
      </button>
      {open && (
        <div id="insights-body" className="stack">
          {insights.error ? (
            <ErrorMessage message={insights.error} onRetry={insights.reload} />
          ) : !insights.data ? (
            <Loading label="Adding things up…" />
          ) : (
            <InsightsBody data={insights.data} />
          )}
        </div>
      )}
    </Card>
  );
}

function InsightsBody({ data }) {
  const people = [...data.people].filter((p) => p.spend_cents > 0 || p.outings_attended > 0)
    .sort((a, b) => b.spend_cents - a.spend_cents || a.name.localeCompare(b.name));
  const note = awardsNote(data.outing_count);
  return (
    <>
      <ul className="stat-grid">
        <li className="stat">
          <span className="muted small">Total spent</span>
          <Money className="stat-value" cents={data.total_spent_cents} />
          <span className="muted small">across {plural(data.outing_count, "outing")}</span>
        </li>
        <li className="stat">
          <span className="muted small">Average tip</span>
          <span className="stat-value">{tipText(data.average_tip)}</span>
          {data.average_tip && (
            <span className="muted small">
              on {plural(data.average_tip.receipt_count, "tipped receipt")}, before discounts
            </span>
          )}
        </li>
        <li className="stat">
          <span className="muted small">Payments saved by netting</span>
          <span className="stat-value">{data.netting.saved}</span>
          <span className="muted small">
            {data.netting.settle_ups.length === 0
              ? "after your first settle-up"
              : `${data.netting.separate} → ${data.netting.netted} across ${plural(data.netting.settle_ups.length, "settle-up")}`}
          </span>
        </li>
      </ul>

      {data.netting.settle_ups.length > 0 && (
        <section className="stack-tight">
          <h3 className="subheading">Each settle-up</h3>
          <ul className="lines">
            {data.netting.settle_ups.map((s) => (
              <li key={s.id} className="line">
                <span className="line-name">
                  {shortDate(s.created_at)}
                  <span className="muted small"> · {plural(s.outing_count, "outing")}
                    {s.seeded && " · sample"}</span>
                </span>
                <span className="muted small">{savingText(s)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="stack-tight">
        <h3 className="subheading">Who spent what</h3>
        <p className="muted small">Each person's shares, added up across every outing.</p>
        <ul className="lines">
          {people.map((p) => (
            <li key={p.id} className="line">
              <Avatar name={p.name} />
              <span className="line-name balance-who">
                <span className="person-name">{p.name}</span>
                <span className="muted small">
                  at {p.outings_attended} of {data.outing_count} · fronted {p.outings_fronted}
                </span>
              </span>
              <Money cents={p.spend_cents} />
            </li>
          ))}
        </ul>
      </section>

      <section className="stack-tight">
        <h3 className="subheading">Awards</h3>
        {note ? (
          <p className="muted">{note}</p>
        ) : (
          <ul className="award-grid">
            {data.awards.map((a) => <AwardCard key={a.key} award={a} />)}
          </ul>
        )}
      </section>
    </>
  );
}
