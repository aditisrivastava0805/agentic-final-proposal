import { describe, expect, test } from "vitest";
import { newKey } from "./key.js";

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

describe("newKey", () => {
  test("uses crypto.randomUUID when the page is a secure context", () => {
    const secure = {
      randomUUID: () => "from-random-uuid",
      getRandomValues: () => { throw new Error("should not be called"); },
    };
    expect(newKey(secure)).toBe("from-random-uuid");
  });

  test("falls back to getRandomValues on plain http (no randomUUID)", () => {
    const insecure = { getRandomValues: (a) => globalThis.crypto.getRandomValues(a) };
    const keys = new Set();
    for (let i = 0; i < 1000; i++) {
      const key = newKey(insecure);
      expect(key).toMatch(UUID_V4);
      keys.add(key);
    }
    expect(keys.size).toBe(1000);
  });

  test("fallback sets the version and variant bits", () => {
    expect(newKey({ getRandomValues: (a) => a.fill(0xff) }))
      .toBe("ffffffff-ffff-4fff-bfff-ffffffffffff");
    expect(newKey({ getRandomValues: (a) => a.fill(0) }))
      .toBe("00000000-0000-4000-8000-000000000000");
  });

  test("the default works in this environment", () => {
    expect(newKey()).toMatch(UUID_V4);
  });
});
