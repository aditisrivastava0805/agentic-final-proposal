import { formatCents } from "../money.js";

/** Displays integer cents from the API. Formatting only, no math. */
export default function Money({ cents, className = "" }) {
  return <span className={`money ${className}`}>{formatCents(cents)}</span>;
}
