// @vitest-environment jsdom
// S-C (decision 131): copying the group chat summary.
import { describe, expect, test, vi } from "vitest";
import { copyText } from "./clipboard.js";

describe("copyText", () => {
  test("uses navigator.clipboard in a secure context", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    const env = { isSecureContext: true, navigator: { clipboard: { writeText } }, document };
    expect(await copyText("hi", env)).toBe(true);
    expect(writeText).toHaveBeenCalledWith("hi");
  });

  test("over plain http, falls back to a selected textarea and the copy command", async () => {
    let copied = null;
    document.execCommand = vi.fn(() => {
      copied = document.activeElement?.value ?? document.querySelector("textarea")?.value;
      return true;
    });
    const env = { isSecureContext: false, navigator: {}, document };
    expect(await copyText("Sushi crew: 2 open outings", env)).toBe(true);
    expect(document.execCommand).toHaveBeenCalledWith("copy");
    expect(copied).toBe("Sushi crew: 2 open outings");
    expect(document.querySelector("textarea")).toBeNull();   // cleaned up
  });

  test("a refused clipboard falls back too", async () => {
    document.execCommand = vi.fn(() => true);
    const writeText = vi.fn().mockRejectedValue(new Error("denied"));
    const env = { isSecureContext: true, navigator: { clipboard: { writeText } }, document };
    expect(await copyText("hi", env)).toBe(true);
    expect(document.execCommand).toHaveBeenCalledWith("copy");
  });

  test("false when nothing can copy, so the text is shown instead", async () => {
    document.execCommand = vi.fn(() => false);
    expect(await copyText("hi", { isSecureContext: false, navigator: {}, document })).toBe(false);
    document.execCommand = vi.fn(() => { throw new Error("nope"); });
    expect(await copyText("hi", { isSecureContext: false, navigator: {}, document })).toBe(false);
    expect(await copyText("hi", { navigator: {} })).toBe(false);
    expect(document.querySelector("textarea")).toBeNull();
  });
});
