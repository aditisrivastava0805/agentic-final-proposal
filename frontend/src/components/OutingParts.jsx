// Pieces shared by the review step and outing detail. Every amount shown
// here came from the API (split.py); this file only formats it.

import Avatar, { AvatarStack } from "./Avatar.jsx";
import BalanceBadge from "./BalanceBadge.jsx";
import Card from "./Card.jsx";
import Money from "./Money.jsx";
import { formatCents } from "../money.js";
import { lockedPersonBadge } from "../settleup.js";

/** Decision 53: warn when items + tax + tip don't match the printed total. */
export function TotalCheck({ matches, printed, computed }) {
  if (matches === null || matches === undefined) return null;
  if (matches) return <p className="check check-ok">✓ Matches the receipt total</p>;
  return (
    <div className="check check-off" role="alert">
      <p>
        This doesn't add up to the receipt total ({formatCents(printed)}). Check the prices?
      </p>
      <p className="small">
        Items, tax and tip come to {formatCents(computed)}. You can still continue.
      </p>
    </div>
  );
}

export function ReceiptSummary({ receipt, actions }) {
  return (
    <Card>
      <div className="row-between">
        <div>
          <h2 className="heading">{receipt.label}</h2>
          <p className="muted small">Paid by {receipt.payer.name}</p>
        </div>
        <Money cents={receipt.computed_total_cents} className="heading" />
      </div>
      {receipt.kind === "even" ? (
        <div className="line">
          <span>Split evenly</span>
          <AvatarStack people={receipt.split_evenly_among} />
        </div>
      ) : (
        <ul className="lines">
          {receipt.items.map((item, i) => (
            <li key={i} className="line">
              <span className="line-name">{item.name}</span>
              <AvatarStack people={item.shared_by} />
              <Money cents={item.price_cents} />
            </li>
          ))}
          <li className="line muted"><span className="line-name">Tax</span><Money cents={receipt.tax_cents} /></li>
          <li className="line muted"><span className="line-name">Tip</span><Money cents={receipt.tip_cents} /></li>
        </ul>
      )}
      <TotalCheck matches={receipt.matches_printed} printed={receipt.printed_total_cents}
                  computed={receipt.computed_total_cents} />
      {actions && <div className="actions">{actions}</div>}
    </Card>
  );
}

/** Decision 61: share, paid and balance from split.py, plus what each person had.
 *  locked ({settleUp, settled}): the outing is in a settle-up (decision 88). Its
 *  requests were netted across outings, so instead of "owes" each card says
 *  "Blair's share: $28.53", with "requested" for people who were sent one. */
export function PersonBreakdown({ people, showReceipt, locked = null }) {
  return (
    <ul className="people">
      {people.map((p) => {
        const badge = locked && lockedPersonBadge(p.id, locked.settleUp, locked.settled);
        return (
          <li key={p.id}>
            <Card className="person">
              {locked ? (
                <div className="row-between">
                  <span className="person-name">
                    <Avatar name={p.name} /> {p.name}'s share: <Money cents={p.share_cents} />
                  </span>
                  {badge && <span className={`badge badge-${badge.tone}`}>{badge.label}</span>}
                </div>
              ) : (
                <div className="row-between">
                  <span className="person-name"><Avatar name={p.name} /> {p.name}</span>
                  <BalanceBadge cents={p.balance_cents} />
                </div>
              )}
              <dl className="figures">
                {!locked && <div><dt>Share</dt><dd><Money cents={p.share_cents} /></dd></div>}
                <div><dt>Paid</dt><dd><Money cents={p.paid_cents} /></dd></div>
              </dl>
              {p.items.length > 0 && (
                <details className="had">
                  <summary>What {p.name} had ({p.items.length})</summary>
                  <ul>
                    {p.items.map((item, i) => (
                      <li key={i} className="line small">
                        <span className="line-name">
                          {item.name}
                          {showReceipt && <span className="muted"> · {item.receipt}</span>}
                        </span>
                        <span className="muted">
                          <Money cents={item.price_cents} />
                          {item.split_ways > 1 ? `, split ${item.split_ways} ways` : ", just them"}
                        </span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </Card>
          </li>
        );
      })}
    </ul>
  );
}
