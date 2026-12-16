// S-C (decisions 127, 128): when to offer "Save these people".
import { describe, expect, test } from "vitest";
import { matchesSet, splitWorthSaving } from "./savedSplits.js";

describe("saved splits", () => {
  const members = [1, 2, 3, 4];
  const saved = [{ id: 1, name: "Sake crew", person_ids: [1, 2] }];

  test("sets match in any order", () => {
    expect(matchesSet([2, 1], [1, 2])).toBe(true);
    expect(matchesSet([1], [1, 2])).toBe(false);
    expect(matchesSet([1, 3], [1, 2])).toBe(false);
  });

  test("offered only for a new set of 2 or more that isn't everyone", () => {
    expect(splitWorthSaving([1, 3], members, saved)).toBe(true);
    expect(splitWorthSaving([3], members, saved)).toBe(false);
    expect(splitWorthSaving([4, 3, 2, 1], members, saved)).toBe(false);
    expect(splitWorthSaving([2, 1], members, saved)).toBe(false);
  });
});
