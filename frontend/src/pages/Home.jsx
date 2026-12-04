// Home: your groups, each with your net balance across its unsettled outings,
// or "Everyone's been asked" once a settle-up has sent its requests (decision 87).

import { Link, useNavigate } from "react-router-dom";
import { useApi } from "../api.js";
import { AvatarStack } from "../components/Avatar.jsx";
import { BigBalance } from "../components/BalanceBadge.jsx";
import Button from "../components/Button.jsx";
import Card from "../components/Card.jsx";
import { EmptyState, ErrorMessage, Loading } from "../components/States.jsx";
import { WhoAreYou, useViewer } from "../components/Viewer.jsx";
import { nothingOpenWords } from "../settleup.js";

export default function Home() {
  const { people, viewer } = useViewer();
  if (people.loading) return <Loading label="Loading…" />;
  if (people.error) return <ErrorMessage message={people.error} onRetry={people.reload} />;
  if (!viewer) {
    return (
      <div className="stack">
        <h1 className="display">Hi there 👋</h1>
        <WhoAreYou />
      </div>
    );
  }
  return <YourGroups viewer={viewer} />;
}

function YourGroups({ viewer }) {
  const navigate = useNavigate();
  const groups = useApi(`/people/${viewer.id}/groups`);
  const add = () => navigate("/outings/new");

  return (
    <div className="stack">
      <header className="page-header">
        <h1 className="display">Your groups</h1>
        <Button onClick={add}>Add an outing</Button>
      </header>

      {groups.loading && <Loading label="Loading your groups…" />}
      {groups.error && <ErrorMessage message={groups.error} onRetry={groups.reload} />}
      {groups.data?.length === 0 && (
        <Card>
          <EmptyState emoji="👋" text="You're not in any groups yet. Start an outing to make one!" />
        </Card>
      )}
      {groups.data?.map((g) => (
        <Card key={g.id} as={Link} to={`/groups/${g.id}`} className="card-link">
          <div className="row-between">
            <h2 className="heading">{g.name}</h2>
            <AvatarStack people={g.members} />
          </div>
          {g.outing_count === 0 ? (
            <p className="muted">No outings yet.</p>
          ) : g.unfinished_settle_up_id !== null && g.unsettled_outing_count === 0 ? (
            <p className="muted">Sending requests for the last settle-up…</p>
          ) : g.unsettled_outing_count === 0 ? (
            <div className="stack-tight">
              <p className="heading">{nothingOpenWords(g.requests_sent_count).title}</p>
              <p className="muted small">{nothingOpenWords(g.requests_sent_count).text}</p>
            </div>
          ) : (
            <div className="row-between">
              <BigBalance cents={g.balance_cents} />
              <span className="muted small">
                {g.unsettled_outing_count} {g.unsettled_outing_count === 1 ? "outing" : "outings"}
              </span>
            </div>
          )}
        </Card>
      ))}
    </div>
  );
}
