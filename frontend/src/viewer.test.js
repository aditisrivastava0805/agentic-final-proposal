import { describe, expect, test } from "vitest";
import { VIEWER_KEY, balanceWords, paymentWords, readViewerId, writeViewerId } from "./viewer.js";

function memoryStorage(initial = {}) {
  const data = { ...initial };
  return {
    getItem: (k) => (k in data ? data[k] : null),
    setItem: (k, v) => { data[k] = String(v); },
    removeItem: (k) => { delete data[k]; },
    data,
  };
}

const throwing = {
  getItem() { throw new Error("blocked"); },
  setItem() { throw new Error("blocked"); },
  removeItem() { throw new Error("blocked"); },
};

describe("viewer storage", () => {
  test("remembers and forgets a person id", () => {
    const storage = memoryStorage();
    expect(readViewerId(storage)).toBeNull();
    expect(writeViewerId(7, storage)).toBe(true);
    expect(storage.data[VIEWER_KEY]).toBe("7");
    expect(readViewerId(storage)).toBe(7);
    expect(writeViewerId(null, storage)).toBe(true);
    expect(readViewerId(storage)).toBeNull();
  });

  test.each(["", "0", "-3", "1.5", "abc", "07", " 7"])("ignores a stored %j", (raw) => {
    expect(readViewerId(memoryStorage({ [VIEWER_KEY]: raw }))).toBeNull();
  });

  test("storage that throws means 'ask again', never a crash", () => {
    expect(readViewerId(throwing)).toBeNull();
    expect(writeViewerId(3, throwing)).toBe(false);
  });

  test("no storage at all", () => {
    expect(readViewerId(null)).toBeNull();
    expect(writeViewerId(3, null)).toBe(false);
  });
});

describe("balanceWords", () => {
  test.each([
    [0, true, "All square"],
    [0, false, "All square"],
    [11088, true, "you're owed $110.88"],
    [-716, true, "you owe $7.16"],
    [4000, false, "is owed $40.00"],
    [-922, false, "owes $9.22"],
  ])("%i cents, you=%s -> %j", (cents, you, words) => {
    expect(balanceWords(cents, you)).toBe(words);
  });
});

describe("paymentWords", () => {
  const blair = { id: 2, name: "Blair" };
  const alex = { id: 1, name: "Alex" };
  const pay = { payer: blair, payee: alex, amount_cents: 2853 };

  test("names when the viewer isn't in it", () => {
    expect(paymentWords(pay, 9)).toBe("Blair pays Alex");
    expect(paymentWords(pay, null)).toBe("Blair pays Alex");
  });
  test("the viewer pays", () => expect(paymentWords(pay, 2)).toBe("You pay Alex"));
  test("the viewer is paid", () => expect(paymentWords(pay, 1)).toBe("Blair pays you"));
});
