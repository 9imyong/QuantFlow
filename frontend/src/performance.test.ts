import { expect, it } from "vitest";
import { summary, won } from "./performance";
it("splits one principal across valid results, including losses", () => {
  const a = { gain: 8, trades: 3, eligible: true };
  expect(
    summary([
      a,
      { ...a, gain: -4, eligible: false },
      { ...a, error: "missing" },
    ]),
  ).toMatchObject({ gain: 2, profit: 20000, count: 2, passed: 1, trades: 6 });
  expect(summary([])).toBeNull();
  expect(won(-25000, true)).toBe("-25,000원");
});
it("keeps unallocated cash in total return", () => {
  expect(summary([{ gain: 10, trades: 1, eligible: true }], 10)).toMatchObject({
    gain: 1,
    profit: 10000,
    allocation: 100000,
  });
});
