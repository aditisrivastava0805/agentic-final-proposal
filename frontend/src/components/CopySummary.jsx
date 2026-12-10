// S-C (decisions 129-131): "Copy for group chat". The text comes from the API,
// built in Python from amounts split.py produced; this only copies it.

import { useState } from "react";
import { api } from "../api.js";
import { copyText } from "../clipboard.js";
import Button from "./Button.jsx";
import { ErrorMessage, Toast } from "./States.jsx";

export default function CopySummary({ path }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);
  const [manual, setManual] = useState(null);   // the text, when copying failed

  const copy = async () => {
    setBusy(true);
    setError(null);
    setManual(null);
    try {
      const { text } = await api(path);
      if (await copyText(text)) setCopied(true);
      else setManual(text);
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };

  return (
    <div className="copy-summary">
      <Button variant="text" onClick={copy} disabled={busy}>
        {busy ? "Copying…" : "Copy for group chat"}
      </Button>
      {error && <ErrorMessage message={error} onRetry={copy} />}
      {manual && (
        <label className="field">
          <span className="field-label">Your browser wouldn't copy it. Select this and copy it:</span>
          <textarea className="input summary-text" readOnly value={manual} rows={manual.split("\n").length}
                    onFocus={(e) => e.target.select()} />
        </label>
      )}
      {copied && <Toast message="Copied! Paste it in your group chat." onDone={() => setCopied(false)} />}
    </div>
  );
}
