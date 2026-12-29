export function simulate(
  bars: { open: number; close: number }[],
  period: number,
) {
  let cash = 1,
    shares = 0,
    peak = 1,
    drawdown = 0,
    trades = 0;
  const values = [1];
  for (let i = period; i < bars.length; i++) {
    const avg =
      bars.slice(i - period, i).reduce((s, b) => s + b.close, 0) / period;
    const long = bars[i - 1].close > avg;
    if (long && !shares) {
      shares = cash / bars[i].open;
      cash = 0;
      trades++;
    }
    if (!long && shares) {
      cash = shares * bars[i].open;
      shares = 0;
      trades++;
    }
    const value = cash + shares * bars[i].close;
    peak = Math.max(peak, value);
    drawdown = Math.min(drawdown, value / peak - 1);
    values.push(value);
  }
  return { values, drawdown, trades };
}
