// S-C (decisions 123, 124): edit an open outing with the add-outing flow. It
// loads the outing as the API's body, opens on review, and Save changes sends
// PUT with the revision it loaded. A locked outing can't be edited (decision 52).

import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import { useApi } from "../api.js";
import { draftFromSaved } from "../draft.js";
import Card from "../components/Card.jsx";
import { EmptyState, ErrorMessage, Loading } from "../components/States.jsx";
import NewOuting from "./NewOuting.jsx";

export default function EditOuting() {
  const { id } = useParams();
  const source = useApi(`/outings/${encodeURIComponent(id)}/edit`);
  const edit = useMemo(() => source.data && draftFromSaved(source.data), [source.data]);
  const back = <Link className="back-link" to={`/outings/${encodeURIComponent(id)}`}>← Back to the outing</Link>;

  if (source.loading) return <div className="stack">{back}<Loading label="Loading the outing…" /></div>;
  if (source.error) {
    return (
      <div className="stack">
        <Link className="back-link" to="/">← Your groups</Link>
        {source.error === "No such outing" ? (
          <Card>
            <EmptyState emoji="🧾" text="We couldn't find that outing. It may have been deleted.">
              <Link className="btn btn-primary" to="/">See your groups</Link>
            </EmptyState>
          </Card>
        ) : (
          <ErrorMessage message={source.error} onRetry={source.reload} />
        )}
      </div>
    );
  }
  if (source.data.locked) {
    return (
      <div className="stack">
        {back}
        <Card>
          <EmptyState emoji="🔒" text="This outing is part of a settle-up, so it can't be changed." />
        </Card>
      </div>
    );
  }
  // key: a different outing or revision starts the flow afresh.
  return <NewOuting key={`${source.data.id}:${source.data.revision}`} edit={edit} />;
}
