// The group's activity feed (S-D, decisions 135, 136): the hub's Activity tab.
// GET /api/groups/<id>/activity, newest first. The text comes from Python
// (activity.py); this only lays it out and formats the time. Unlike Insights
// it fetches again each time the tab is selected, so it's current.

import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { useApi } from "../api.js";
import Avatar from "./Avatar.jsx";
import Card from "./Card.jsx";
import { EmptyState, ErrorMessage, Loading } from "./States.jsx";

const localDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** "Today · 8:24 PM", "Yesterday · 9:05 AM", else "Dec 10 · 7:02 PM", in the
 *  viewer's own time zone (days are compared in local time). Display only. */
export function activityTime(iso, now = new Date()) {
  const when = new Date(iso);
  const time = when.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const today = localDay(now);
  const yesterday = localDay(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1));
  const day = localDay(when) === today ? "Today"
    : localDay(when) === yesterday ? "Yesterday"
      : when.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return `${day} · ${time}`;
}

/** Where an entry leads: its outing (unless deleted) or its settle-up. */
export function activityLink(entry) {
  if (entry.outing_id) return `/outings/${entry.outing_id}`;
  if (entry.settle_up_id) return `/settle-ups/${entry.settle_up_id}`;
  return null;
}

export default function ActivityPanel({ groupId, active }) {
  const feed = useApi(`/groups/${encodeURIComponent(groupId)}/activity`);
  const { reload } = feed;
  // The first fetch happens on mount; later selections of the tab fetch again.
  const shownBefore = useRef(false);
  useEffect(() => {
    if (!active) return;
    if (shownBefore.current) reload();
    shownBefore.current = true;
  }, [active, reload]);

  if (feed.error) {
    return <Card><ErrorMessage message={feed.error} onRetry={feed.reload} /></Card>;
  }
  if (!Array.isArray(feed.data)) {
    return <Card><Loading label="Loading what's happened…" /></Card>;
  }
  if (feed.data.length === 0) {
    return (
      <Card>
        <EmptyState emoji="📰"
                    text="Nothing here yet. Adding, editing and settling up will show up here." />
      </Card>
    );
  }
  return (
    <Card className="stack-tight">
      <h2 className="heading">What's happened</h2>
      <ul className="lines activity">
        {feed.data.map((entry) => <ActivityLine key={entry.id} entry={entry} />)}
      </ul>
    </Card>
  );
}

/** Phone polish 2 (decision 136): a row with somewhere to go is one tap
 *  target (the link stretches over the row, no underline, a "›" at the end).
 *  A row with nowhere to go has none of that, so it doesn't look tappable. */
function ActivityLine({ entry }) {
  const to = activityLink(entry);
  return (
    <li className={`line activity-line ${to ? "activity-line-linked" : ""}`}>
      {entry.actor
        ? <Avatar name={entry.actor.name} />
        : <span className="activity-icon" aria-hidden="true">🤝</span>}
      <span className="line-name activity-text">
        {to ? <Link className="row-link" to={to}>{entry.text}</Link> : <span>{entry.text}</span>}
        <span className="muted small">
          {activityTime(entry.created_at)}
          {entry.seeded && <> <span className="badge badge-settled">sample</span></>}
        </span>
      </span>
      {to && <span className="row-chevron muted" aria-hidden="true">›</span>}
    </li>
  );
}
