// The celebration when everyone's been asked (decision 94, DESIGN.md "Motion
// and delight"): a full-window confetti burst from two cannons in the bottom
// corners, about 2.8 s, then it removes itself. Hand-rolled on one <canvas>;
// the physics lives in confetti.js. Colors are read from tokens.css at run
// time, so nothing here hard-codes one.
//
// With "reduce motion" there are no particles: the page shows a static 🎉
// heading with one short scale-in instead.

import { useCallback, useEffect, useRef, useState } from "react";
import {
  DURATION_MS, FIRST_WAVE, SECOND_WAVE, SECOND_WAVE_AT_MS, makeWave, opacityAt, step,
} from "../confetti.js";
import { justFinished } from "../settleup.js";

const TOKENS = ["--color-primary", "--color-accent", "--color-owed", "--color-owe", "--color-surface"];
export const CELEBRATED_KEY = "billSplitter.celebratedSettleUps";

export function prefersReducedMotion() {
  try {
    return globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
  } catch {
    return false;
  }
}

/** Remember that this settle-up was celebrated in this tab. Returns false if it
 *  already was. If storage is unavailable, says yes: the hook's ref still
 *  keeps it to once per page. */
export function markCelebrated(settleUpId, storage = globalThis.sessionStorage) {
  try {
    const seen = JSON.parse(storage?.getItem(CELEBRATED_KEY) ?? "[]");
    const ids = Array.isArray(seen) ? seen : [];
    if (ids.includes(settleUpId)) return false;
    storage?.setItem(CELEBRATED_KEY, JSON.stringify([...ids, settleUpId]));
    return true;
  } catch {
    return true;
  }
}

/** Whether to celebrate, and how: "burst" (particles), "static" (reduced
 *  motion), "finished" (the burst has ended; keep the 🎉) or null.
 *  Fires once: only when this page saw the settle-up unfinished (or arrived
 *  from Approve) and now sees it completed, never on a refresh, a re-render or
 *  a later visit. */
export function useCelebration(view, arrivedFromApprove) {
  const previous = useRef(arrivedFromApprove ? "sending" : undefined);
  const fired = useRef(false);
  const [mode, setMode] = useState(null);

  useEffect(() => {
    if (!view) return;
    if (!fired.current && justFinished(previous.current, view) && markCelebrated(view.id)) {
      fired.current = true;
      setMode(prefersReducedMotion() ? "static" : "burst");
    }
    previous.current = view.state;
  }, [view]);

  const done = useCallback(() => setMode((m) => (m === "burst" ? "finished" : m)), []);
  return [mode, done];
}

/** The burst itself. Calls onDone when it's over (or at once if the browser
 *  can't draw), and the parent unmounts it. */
export default function Celebration({ onDone }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext?.("2d");
    if (!ctx) {
      onDone();
      return undefined;
    }
    const width = window.innerWidth;
    const height = window.innerHeight;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    ctx.scale(ratio, ratio);

    const css = getComputedStyle(document.documentElement);
    const colors = TOKENS.map((name) => css.getPropertyValue(name).trim()).filter(Boolean);
    let pieces = makeWave({ width, height, count: FIRST_WAVE, colors });
    let secondWave = false;
    const start = performance.now();
    let last = start;
    let frame;

    const draw = (now) => {
      const elapsed = now - start;
      if (!secondWave && elapsed >= SECOND_WAVE_AT_MS) {
        pieces = pieces.concat(makeWave({ width, height, count: SECOND_WAVE, colors }));
        secondWave = true;
      }
      step(pieces, Math.min((now - last) / 1000, 0.05));   // cap: a hidden tab resumes calmly
      last = now;
      ctx.clearRect(0, 0, width, height);
      ctx.globalAlpha = opacityAt(elapsed);
      for (const p of pieces) {
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rotation);
        ctx.fillStyle = p.color;
        if (p.shape === "circle") {
          ctx.beginPath();
          ctx.arc(0, 0, p.size / 2, 0, Math.PI * 2);
          ctx.fill();
        } else {
          ctx.scale(1, Math.cos(p.phase));   // a tumbling paper strip
          ctx.fillRect(-p.size / 2, -p.size / 3, p.size, (p.size * 2) / 3);
        }
        ctx.restore();
      }
      if (elapsed >= DURATION_MS) {
        onDone();
        return;
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [onDone]);

  return <canvas ref={canvasRef} className="confetti-overlay" aria-hidden="true" />;
}
