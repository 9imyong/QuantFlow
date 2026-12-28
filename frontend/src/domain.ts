import type { UTCTimestamp } from "lightweight-charts";
export type Stock = {
  code: string;
  name: string;
  price: number;
  change: number;
  bars: {
    time: UTCTimestamp;
    open: number;
    high: number;
    low: number;
    close: number;
    volume: number;
  }[];
};
export type Order = {
  id: string;
  created: string;
  side: "BUY" | "SELL";
  quantity: number;
  limit: number | null;
  status: string;
  reason: string;
  code: string;
  fills: { price: number; quantity: number }[];
  events: { status: string }[];
};
export type Snapshot = {
  mode: "MOCK";
  cash: number;
  equity: number;
  available: number;
  halted: boolean;
  market: Stock[];
  positions: { code: string; quantity: number; cost: number; value: number }[];
  orders: Order[];
};
export const money = (value: number) => value.toLocaleString("ko-KR");
export function maximum(
  side: string,
  price: number,
  cash: number,
  held: number,
) {
  if (price <= 0) return 0;
  return Math.min(
    Math.floor(3000000 / price),
    side === "BUY" ? Math.floor(cash / price) : held,
  );
}
export const labels: Record<string, string> = {
  FILLED: "체결 완료",
  OPEN: "미체결",
  CANCELLED: "취소",
  REJECTED: "거절",
  PARTIAL: "부분 체결",
  SUBMITTED: "접수",
  UNKNOWN: "미확인",
};
