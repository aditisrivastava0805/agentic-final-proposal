import { describe, expect, test } from "vitest";
import { centsToInput, formatCents, parseDollars } from "./money.js";

describe("parseDollars", () => {
  test.each([
    ["12.50", 1250],
    ["12.5", 1250],
    ["12", 1200],
    ["12.", 1200],
    [".99", 99],
    ["0.07", 7],
    ["0", 0],
    ["-0", 0],
    ["$1,234.56", 123456],
    ["1,234,567.89", 123456789],
    ["  $ 7.00 ", 700],
    ["-5.00", -500],
    ["−5", -500],
    ["-$5", -500],
    ["0012.30", 1230],
    ["131.66", 13166],
  ])("%j -> %i cents", (text, cents) => {
    expect(parseDollars(text)).toBe(cents);
  });

  test.each([
    "", " ", ".", "$", "-", "abc", "12.345", "1.2.3", "12,34", "1,2345",
    "$-5", "--5", "5-", "1e3", "Infinity", "12 50", "9999999999999999",
  ])("%j is not money", (text) => {
    expect(parseDollars(text)).toBeNull();
  });

  test("null and undefined are not money", () => {
    expect(parseDollars(null)).toBeNull();
    expect(parseDollars(undefined)).toBeNull();
  });
});

describe("formatCents", () => {
  test.each([
    [0, "$0.00"],
    [7, "$0.07"],
    [99, "$0.99"],
    [100, "$1.00"],
    [922, "$9.22"],
    [13166, "$131.66"],
    [123456, "$1,234.56"],
    [100000000, "$1,000,000.00"],
    [-500, "−$5.00"],
    [-123456, "−$1,234.56"],
  ])("%i -> %s", (cents, text) => {
    expect(formatCents(cents)).toBe(text);
  });

  test.each([1.5, NaN, "100", null])("%j is refused", (value) => {
    expect(() => formatCents(value)).toThrow();
  });
});

describe("centsToInput", () => {
  test.each([
    [0, "0.00"],
    [7, "0.07"],
    [1250, "12.50"],
    [-500, "-5.00"],
    [123456, "1234.56"],
  ])("%i -> %s", (cents, text) => {
    expect(centsToInput(cents)).toBe(text);
  });

  test("parseDollars reads back every value", () => {
    for (const cents of [0, 1, 9, 10, 99, 100, 101, 1250, -1, -99, -500, 13166, 999999999]) {
      expect(parseDollars(centsToInput(cents))).toBe(cents);
      expect(parseDollars(formatCents(cents))).toBe(cents);
    }
  });
});
