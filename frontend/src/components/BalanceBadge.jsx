import { formatCents } from "../money.js";

/** A balance from split.py, in words as well as color (decision 70: names, not "you"). */
export default function BalanceBadge({ cents }) {
  if (cents === 0) return <span className="badge badge-settled">All square</span>;
  if (cents > 0) {
    return <span className="badge badge-owed money">is owed {formatCents(cents)}</span>;
  }
  return <span className="badge badge-owe money">owes {formatCents(-cents)}</span>;
}
