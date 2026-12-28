import { it, expect } from "vitest";
import { maximum } from "./domain";
it("매수 가능 수량은 현금과 주문 한도 이내", () => {
  expect(maximum("BUY", 73800, 10000000, 25)).toBe(40);
  expect(maximum("BUY", 73800, 147599, 25)).toBe(1);
});
it("매도 가능 수량은 보유량 이내", () => {
  expect(maximum("SELL", 73800, 0, 25)).toBe(25);
  expect(maximum("SELL", 73800, 0, 0)).toBe(0);
});
