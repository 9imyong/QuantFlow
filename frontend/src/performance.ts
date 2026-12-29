export const principal = 1_000_000;
export const won = (v: number, signed = false) =>
  Math.round(v).toLocaleString("ko-KR", {
    signDisplay: signed ? "exceptZero" : "auto",
  }) + "원";
export const rate = (v: number) => (v > 0 ? "+" : "") + v.toFixed(2) + "%";
export const color = (v: number) => (v > 0 ? "up" : v < 0 ? "down" : "muted");
export function summary(
  rows: { gain: number; error?: string; eligible: boolean; trades: number }[],
  cap = 100,
) {
  const valid = rows.filter((x) => !x.error && Number.isFinite(x.gain));
  if (!valid.length) return null;
  const weight = Math.min(1 / valid.length, cap / 100);
  const gain = valid.reduce((sum, x) => sum + x.gain, 0) * weight;
  return {
    gain,
    profit: (principal * gain) / 100,
    count: valid.length,
    allocation: principal * weight,
    passed: valid.filter((x) => x.eligible).length,
    trades: valid.reduce((sum, x) => sum + x.trades, 0),
  };
}
