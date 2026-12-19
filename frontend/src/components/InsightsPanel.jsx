// Group insights (X1): the hub's Insights tab (decision 105). It mounts the
// first time the tab opens, which is when it fetches
// GET /api/groups/<id>/insights; everything shown is computed in Python
// (insights.py from split.py's shares) and only formatted here.

import { useApi } from "../api.js";
import {
  awardsNote, nettingValue, plural, savingText, shortDate, showEachSettleUp, tipText,
} from "../insights.js";
import AwardCard from "./AwardCard.jsx";
import Avatar from "./Avatar.jsx";
import Card from "./Card.jsx";
import Money from "./Money.jsx";
import { EmptyState, ErrorMessage, Loading } from "./States.jsx";

export default function InsightsPanel({ groupId, outingCount }) {
  const insights = useApi(outingCount === 0 ? null : `/groups/${encodeURIComponent(groupId)}/insights`);
  if (outingCount === 0) {
    return (
      <Card>
        <EmptyState emoji="✨" text="Insights and awards appear once the group has outings." />
      </Card>
    );
  }
  return (
    <Card className="insights stack">
      <h2 className="heading">Group insights ✨</h2>
      {insights.error ? (
        <ErrorMessage message={insights.error} onRetry={insights.reload} />
      ) : !insights.data ? (
        <Loading label="Adding things up…" />
      ) : (
        <InsightsBody data={insights.data} />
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
          <span className="stat-value">{nettingValue(data.netting.saved)}</span>
          <span className="muted small">
            {data.netting.settle_ups.length === 0
              ? "after your first settle-up"
              : `${data.netting.separate} → ${data.netting.netted} across ${plural(data.netting.settle_ups.length, "settle-up")}`}
          </span>
        </li>
      </ul>

      {showEachSettleUp(data.netting.settle_ups) && (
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
                  came to {p.outings_attended} of {data.outing_count} · paid for {p.outings_fronted}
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
