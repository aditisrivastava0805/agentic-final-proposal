// Step 3: what we read from the receipt, and whether it matches the printed
// total. The total comes from split.py via POST /api/receipt-total (decision 66).

import { useEffect, useMemo, useState } from "react";
import { api } from "../../api.js";
import { checkReceipt } from "../../draft.js";
import Button from "../../components/Button.jsx";
import Card from "../../components/Card.jsx";
import Money from "../../components/Money.jsx";
import { TotalCheck } from "../../components/OutingParts.jsx";
import StepHeader, { StepFooter } from "../../components/StepHeader.jsx";
import { ErrorMessage, Loading } from "../../components/States.jsx";

export default function StepResults({ receipt, group, goTo }) {
  const amounts = useMemo(() => checkReceipt(receipt).amounts, [receipt]);
  const [result, setResult] = useState({ data: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const payer = group.data?.members.find((m) => m.id === receipt.payerId);

  useEffect(() => {
    const controller = new AbortController();
    setResult({ data: null, error: null });
    api("/receipt-total", { method: "POST", body: amounts, signal: controller.signal })
      .then((data) => setResult({ data, error: null }))
      .catch((e) => e.name !== "AbortError" && setResult({ data: null, error: e.message }));
    return () => controller.abort();
  }, [amounts, attempt]);

  const { data, error } = result;
  return (
    <div className="stack flow">
      <StepHeader step={3} title="Does this look right?" subtitle="Check it against the paper receipt." />
      {error && <ErrorMessage message={error} onRetry={() => setAttempt((n) => n + 1)} />}
      {!error && !data && <Loading label="Adding it up…" />}
      {data && (
        <Card>
          <div>
            <h2 className="heading">{receipt.label}</h2>
            {payer && <p className="muted small">Paid by {payer.name}</p>}
          </div>
          {amounts.kind === "itemized" ? (
            <ul className="lines">
              {amounts.items.map((item, i) => (
                <li key={i} className={`line ${item.price_cents < 0 ? "line-discount" : ""}`}>
                  <span className="line-name">{item.name}</span>
                  <Money cents={item.price_cents} />
                </li>
              ))}
              <li className="line muted"><span className="line-name">Tax</span><Money cents={amounts.tax_cents} /></li>
              <li className="line muted"><span className="line-name">Tip</span><Money cents={amounts.tip_cents} /></li>
            </ul>
          ) : (
            <p className="muted">Split evenly</p>
          )}
          <div className="line line-total">
            <span className="line-name">Total</span>
            <Money cents={data.computed_total_cents} />
          </div>
          <TotalCheck matches={data.matches_printed} printed={data.printed_total_cents}
                      computed={data.computed_total_cents} />
          {data.matches_printed === null && amounts.kind === "itemized" && (
            <p className="muted small">No printed total to check against.</p>
          )}
        </Card>
      )}
      <StepFooter>
        <Button variant="secondary" onClick={() => goTo(2)}>Back</Button>
        <Button onClick={() => goTo(4)} disabled={!data}>Next</Button>
      </StepFooter>
    </div>
  );
}
