// A short confetti burst when everyone's been asked (DESIGN.md "Motion and
// delight", decision 94). CSS only, token colors only, gone after a second.
// With "reduce motion" the pieces never render; the page's 🎉 stays.

import { useEffect, useState } from "react";

const COLORS = ["var(--color-accent)", "var(--color-primary)", "var(--avatar-1)", "var(--avatar-2)",
                "var(--avatar-3)", "var(--avatar-4)", "var(--avatar-5)", "var(--avatar-6)"];
const PIECES = 20;
const SHOWN_MS = 1200;

export default function Celebration() {
  const [shown, setShown] = useState(true);
  useEffect(() => {
    const timer = setTimeout(() => setShown(false), SHOWN_MS);
    return () => clearTimeout(timer);
  }, []);
  if (!shown) return null;
  return (
    <span className="confetti" aria-hidden="true">
      {Array.from({ length: PIECES }, (_, i) => (
        <span key={i} className="confetti-piece" style={{
          left: `${(i * 97) % 100}%`,
          background: COLORS[i % COLORS.length],
          animationDelay: `${(i % 5) * 40}ms`,
          "--drift": `${((i * 37) % 80) - 40}px`,
        }} />
      ))}
    </span>
  );
}
