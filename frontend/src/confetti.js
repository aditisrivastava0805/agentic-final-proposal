// The confetti burst's physics (decision 94), with no DOM: the component in
// components/Celebration.jsx draws what this computes on a <canvas>.
//
// Two cannons sit in the bottom corners and fire up and toward the middle of
// the window. Pieces then slow down (air drag), fall (gravity), spin, and
// wobble sideways a little, so they flutter down like paper. Positions are in
// CSS pixels; time is in seconds.

export const FIRST_WAVE = 160;
export const SECOND_WAVE = 40;
export const SECOND_WAVE_AT_MS = 300;
export const DURATION_MS = 2800;
export const FADE_MS = 500;
export const MIN_SIZE = 10;
export const MAX_SIZE = 14;

const GRAVITY = 900;          // px/s², pulls down
const DRAG = 1.0;             // per second: share of speed lost to the air
const WOBBLE = 60;            // px/s, sideways flutter

/** `count` pieces, half from each bottom corner. `colors` are CSS color
 *  strings (read from tokens.css by the caller); `random` returns [0, 1). */
export function makeWave({ width, height, count, colors, random = Math.random }) {
  const pieces = [];
  for (let i = 0; i < count; i++) {
    const fromLeft = i % 2 === 0;
    // Up and inward. Sideways speed scales with the width and upward speed
    // with the height, so on any window the two sprays meet around the middle
    // and reach its upper part.
    const direction = fromLeft ? 1 : -1;
    pieces.push({
      x: fromLeft ? 0 : width,
      y: height,
      vx: width * (0.3 + random() * 0.45) * direction,
      vy: -height * (1.5 + random() * 0.6),
      size: MIN_SIZE + random() * (MAX_SIZE - MIN_SIZE),
      shape: i % 3 === 0 ? "circle" : "rect",
      color: colors[Math.floor(random() * colors.length)],
      rotation: random() * Math.PI * 2,
      spin: (random() - 0.5) * 12,          // radians per second
      phase: random() * Math.PI * 2,        // where in its wobble it starts
      fromLeft,
    });
  }
  return pieces;
}

/** Advance every piece by dt seconds (changes them in place, for speed). */
export function step(pieces, dt) {
  const keep = Math.exp(-DRAG * dt);
  for (const p of pieces) {
    p.vx *= keep;
    p.vy = p.vy * keep + GRAVITY * dt;
    p.phase += dt * 6;
    p.x += (p.vx + Math.sin(p.phase) * WOBBLE) * dt;
    p.y += p.vy * dt;
    p.rotation += p.spin * dt;
  }
  return pieces;
}

/** 1 until the last FADE_MS of the burst, then down to 0. */
export function opacityAt(elapsedMs) {
  const fadeStart = DURATION_MS - FADE_MS;
  if (elapsedMs <= fadeStart) return 1;
  return Math.max(0, 1 - (elapsedMs - fadeStart) / FADE_MS);
}
