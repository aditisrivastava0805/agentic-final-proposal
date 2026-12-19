// The share strip's pure parts (phone polish 2, decision 142): which letters
// each avatar shows, and how many people fit in its two rows. No money here.

import { expect, test } from "vitest";
import { stripLabels, visibleCount } from "./shareStrip.js";

const people = (...names) => names.map((name, i) => ({ id: i + 1, name }));

test("one letter when nobody shares an initial", () => {
  expect(stripLabels(people("Alex", "Bob", "Cam"))).toEqual({ 1: "A", 2: "B", 3: "C" });
});

test("Blair, Bob, Cam and Casey: two letters each, all different", () => {
  expect(stripLabels(people("Blair", "Bob", "Cam", "Casey", "Drew")))
    .toEqual({ 1: "Bl", 2: "Bo", 3: "Cm", 4: "Cs", 5: "D" });
});

test("case is ignored; a name that starts another falls back to its first two letters", () => {
  expect(stripLabels(people("al", "Alex"))).toEqual({ 1: "Al", 2: "Ae" });   // "al" has no letter of its own
  expect(stripLabels(people("amy", "Ann"))).toEqual({ 1: "Am", 2: "An" });
});

test("everyone fits: all shown, no more button", () => {
  // Row tops relative to the strip: two rows of 44px.
  expect(visibleCount([0, 0, 0, 0, 44, 44, 44], 44)).toEqual({ shown: 7, more: false });
});

test("someone in a third row: the last slot of row 2 becomes the more button", () => {
  expect(visibleCount([0, 0, 0, 0, 44, 44, 44, 44, 88], 44)).toEqual({ shown: 7, more: true });
});

test("nobody yet", () => {
  expect(visibleCount([], 44)).toEqual({ shown: 0, more: false });
});
