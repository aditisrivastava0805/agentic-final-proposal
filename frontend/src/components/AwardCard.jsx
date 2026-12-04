// One award from GET /api/groups/<id>/insights (X1): an emoji badge on the
// warm accent fill, the title, who won (co-winners in the API's order) and a
// one-line why. Playful and kind; none are about owing money.

import { winnersText } from "../insights.js";
import Avatar from "./Avatar.jsx";

export default function AwardCard({ award }) {
  return (
    <li className="award-card">
      <span className="award-badge" aria-hidden="true">{award.emoji}</span>
      <div className="award-body">
        <h3 className="award-title">{award.title}</h3>
        <p className="award-winners">
          {award.winners.length > 0 && (
            <span className="avatar-stack" aria-hidden="true">
              {award.winners.map((w) => <Avatar key={w.id} name={w.name} />)}
            </span>
          )}
          <span className="person-name">{winnersText(award.winners)}</span>
        </p>
        <p className="muted small">{award.why}</p>
      </div>
    </li>
  );
}
