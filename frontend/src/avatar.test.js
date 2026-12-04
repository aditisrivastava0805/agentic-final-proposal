import { describe, expect, test } from "vitest";
import { avatarColor, fnv1a } from "./avatar.js";

describe("avatarColor (decision 95)", () => {
  test("FNV-1a matches the published test values", () => {
    expect(fnv1a("")).toBe(0x811c9dc5);
    expect(fnv1a("a")).toBe(0xe40c292c);
    expect(fnv1a("foobar")).toBe(0xbf9cf968);
  });

  test("always one of the six colors, and the same for the same name", () => {
    for (const name of ["Alex", "Blair", "Zoë", "", "Mary Jane"]) {
      const color = avatarColor(name);
      expect(color).toBeGreaterThanOrEqual(1);
      expect(color).toBeLessThanOrEqual(6);
      expect(avatarColor(name)).toBe(color);
    }
  });

  test("Alex, Blair, Emery and Harper no longer share pale blue", () => {
    const colors = ["Alex", "Blair", "Emery", "Harper"].map(avatarColor);
    expect(new Set(colors).size).toBe(4);
  });

  test("the Sushi crew's seven people use five of the six colors", () => {
    const crew = ["Alex", "Blair", "Casey", "Drew", "Emery", "Finley", "Gray"];
    expect(new Set(crew.map(avatarColor)).size).toBe(5);
  });

  test("Pizza night's three people all differ", () => {
    expect(new Set(["Alex", "Bob", "Cam"].map(avatarColor)).size).toBe(3);
  });
});
