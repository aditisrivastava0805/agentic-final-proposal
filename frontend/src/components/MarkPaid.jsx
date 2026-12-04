// Mark a delivered payment request paid, or undo it (S-A, decisions 106-108).
// Only its payer or payee sees the button. The API call names the end state
// (PUT .../paid or DELETE .../paid), so a double click or a retried request
// lands in the same place; the button is also disabled while one is in flight.

import { useState } from "react";
import { api } from "../api.js";
import { canMarkPaid } from "../settleup.js";
import Button from "./Button.jsx";
import { ErrorMessage } from "./States.jsx";

export default function MarkPaid({ settleUpId, payment, viewerId, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  if (!canMarkPaid(payment, viewerId)) return null;
  const paid = Boolean(payment.paid);

  const toggle = async () => {
    setBusy(true);
    setError(null);
    try {
      const view = await api(`/settle-ups/${settleUpId}/payments/${payment.position}/paid`,
                             { method: paid ? "DELETE" : "PUT" });
      onChanged?.(view);
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };

  return (
    <div className="stack-tight mark-paid">
      <Button variant={paid ? "text" : "secondary"} onClick={toggle} disabled={busy}>
        {busy ? "Saving…" : paid ? "Undo" : "Mark paid"}
      </Button>
      {error && <ErrorMessage message={error} />}
    </div>
  );
}
