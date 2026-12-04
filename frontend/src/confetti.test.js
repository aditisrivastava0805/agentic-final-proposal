import { describe, expect, test } from "vitest";
import {
  DURATION_MS, FADE_MS, FIRST_WAVE, MAX_SIZE, MIN_SIZE, SECOND_WAVE, makeWave, opacityAt, step,
} from "./confetti.js";

const COLORS = ["#005F73", "#EE9B00", "#047857", "#BB3E03", "#FFFFFF"];

function seeded(seed = 1) {
  let s = seed;
  return () => {
    s = (s * 16807) % 2147483647;
    return (s - 1) / 2147483646;
  };
}

const wave = (count) => makeWave({ width: 1280, height: 800, count, colors: COLORS, random: seeded() });

describe("confetti (decision 94)", () => {
  test("two waves of about 200 pieces in all", () => {
    expect(FIRST_WAVE + SECOND_WAVE).toBeGreaterThanOrEqual(150);
    expect(FIRST_WAVE + SECOND_WAVE).toBeLessThanOrEqual(200);
    expect(wave(FIRST_WAVE)).toHaveLength(FIRST_WAVE);
  });

  test("pieces are 10-14 px, both shapes, and only the given colors", () => {
    const pieces = wave(FIRST_WAVE);
    for (const p of pieces) {
      expect(p.size).toBeGreaterThanOrEqual(MIN_SIZE);
      expect(p.size).toBeLessThanOrEqual(MAX_SIZE);
      expect(COLORS).toContain(p.color);
    }
    expect(new Set(pieces.map((p) => p.shape))).toEqual(new Set(["rect", "circle"]));
  });

  test("two cannons in the bottom corners, aimed up and toward the middle", () => {
    const pieces = wave(FIRST_WAVE);
    const left = pieces.filter((p) => p.fromLeft);
    const right = pieces.filter((p) => !p.fromLeft);
    expect(left.length).toBe(right.length);
    for (const p of left) expect([p.x, p.y, p.vx > 0, p.vy < 0]).toEqual([0, 800, true, true]);
    for (const p of right) expect([p.x, p.y, p.vx < 0, p.vy < 0]).toEqual([1280, 800, true, true]);
  });

  test("gravity wins: pieces rise, then come down", () => {
    const pieces = wave(20);
    const start = pieces.map((p) => p.y);
    step(pieces, 0.3);
    expect(pieces.every((p, i) => p.y < start[i])).toBe(true);          // still rising
    for (let i = 0; i < 60; i++) step(pieces, 1 / 60);
    expect(pieces.every((p) => p.vy > 0)).toBe(true);                   // now falling
  });

  test("fully visible, then fades out over the last part", () => {
    expect(opacityAt(0)).toBe(1);
    expect(opacityAt(DURATION_MS - FADE_MS)).toBe(1);
    expect(opacityAt(DURATION_MS - FADE_MS / 2)).toBeCloseTo(0.5);
    expect(opacityAt(DURATION_MS)).toBe(0);
  });
});
