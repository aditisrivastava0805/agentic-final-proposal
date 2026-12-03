// Temporary start page until W2 builds Home: add an outing, or open a saved one.

import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api.js";
import Button from "../components/Button.jsx";
import Card from "../components/Card.jsx";
import Money from "../components/Money.jsx";
import { AvatarStack } from "../components/Avatar.jsx";
import { EmptyState, ErrorMessage, Loading } from "../components/States.jsx";

export default function Start() {
  const navigate = useNavigate();
  const [state, setState] = useState({ groups: null, error: null });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setState({ groups: null, error: null });
    api("/groups")
      .then((list) => Promise.all(list.map((g) => api(`/groups/${g.id}`))))
      .then((groups) => live && setState({ groups, error: null }))
      .catch((error) => live && setState({ groups: null, error: error.message }));
    return () => { live = false; };
  }, [attempt]);

  const add = () => navigate("/outings/new");
  const { groups, error } = state;
  const anyOutings = groups?.some((g) => g.outings.length > 0);

  return (
    <div className="stack">
      <header className="page-header">
        <h1 className="display">Your outings</h1>
        {anyOutings && <Button onClick={add}>Add an outing</Button>}
      </header>

      {error && <ErrorMessage message={error} onRetry={() => setAttempt((n) => n + 1)} />}
      {!error && !groups && <Loading label="Loading your groups…" />}
      {groups && !anyOutings && (
        <Card>
          <EmptyState emoji="🍣" text="No outings yet. Add your first one!">
            <Button onClick={add}>Add an outing</Button>
          </EmptyState>
        </Card>
      )}
      {anyOutings && groups.map((g) => (
        <Card key={g.id}>
          <div className="row-between">
            <h2 className="heading">{g.name}</h2>
            <AvatarStack people={g.members} />
          </div>
          {g.outings.length === 0 ? (
            <p className="muted">No outings yet.</p>
          ) : (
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
          )}
        </Card>
      ))}
    </div>
  );
}
