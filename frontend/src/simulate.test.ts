import { expect, test } from "vitest";
import { simulate } from "./simulate";
test("매수 신호 다음 봉 시가로 진입하고 하락 신호 다음 시가로 청산", () => {
  const r = simulate(
    [
      { open: 10, close: 10 },
      { open: 10, close: 12 },
      { open: 20, close: 10 },
      { open: 15, close: 30 },
    ],
    2,
  );
  expect(r.values).toEqual([1, 0.5, 0.75]);
  expect(r.trades).toBe(2);
  expect(r.drawdown).toBe(-0.5);
});
