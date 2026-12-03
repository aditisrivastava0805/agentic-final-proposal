import { balanceWords } from "../viewer.js";
import Money from "./Money.jsx";

/** A balance from split.py, in words as well as color. you=true says "you're
 *  owed" / "you owe"; otherwise it reads after the person's name. */
export default function BalanceBadge({ cents, you = false }) {
  const tone = cents === 0 ? "settled" : cents > 0 ? "owed" : "owe";
  return <span className={`badge badge-${tone} money`}>{balanceWords(cents, you)}</span>;
}

/** The viewer's balance, large: words above, amount in display type. */
export function BigBalance({ cents }) {
  if (cents === 0) return <p className="display muted">All square</p>;
  const owed = cents > 0;
  return (
    <div className="big-balance">
      <p className="small muted">{owed ? "You're owed" : "You owe"}</p>
      <Money cents={Math.abs(cents)} className={`display ${owed ? "text-owed" : "text-owe"}`} />
    </div>
  );
}
