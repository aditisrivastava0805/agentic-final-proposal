// Loading, error and empty states: every page needs all three (DESIGN.md).

import { useEffect } from "react";
import Button from "./Button.jsx";

export function Loading({ label = "Loading…" }) {
  return (
    <div className="state" role="status">
      <span className="spinner" aria-hidden="true" />
      <p className="muted">{label}</p>
    </div>
  );
}

export function ErrorMessage({ message, onRetry }) {
  return (
    <div className="error-box" role="alert">
      <p>{message}</p>
      {onRetry && <Button variant="secondary" onClick={onRetry}>Try again</Button>}
    </div>
  );
}

export function EmptyState({ emoji, text, children }) {
  return (
    <div className="state">
      {emoji && <p className="state-emoji" aria-hidden="true">{emoji}</p>}
      <p>{text}</p>
      {children}
    </div>
  );
}

/** Bottom-of-screen note that dismisses itself after 3 seconds. */
export function Toast({ message, onDone }) {
  useEffect(() => {
    const timer = setTimeout(onDone, 3000);
    return () => clearTimeout(timer);
  }, [onDone]);
  return <div className="toast" role="status">{message}</div>;
}
