import { useState } from "react";
import type { Holding } from "./Toss";

const palette = [
  "#34cba8",
  "#629dfa",
  "#ae91ff",
  "#f4b653",
  "#fa8097",
  "#38b7d4",
  "#8493a9",
];
const pct = (v: number) => (v * 100).toFixed(1) + "%";

export function Allocation({
  items,
  open,
}: {
  items: Holding[];
  open: (item: Holding) => void;
}) {
  const currencies = ["KRW", "USD"].filter((c) =>
    items.some((h) => h.currency === c && +h.value > 0),
  );
  const [choice, set] = useState("");
  const currency = currencies.includes(choice) ? choice : currencies[0];
  if (!currency) return null;
  const holdings = items
    .filter((h) => h.currency === currency && +h.value > 0)
    .sort((a, b) => +b.value - +a.value);
  const total = holdings.reduce((n, h) => n + Number(h.value), 0);
  const slices = holdings
    .slice(0, 6)
    .map((h) => ({
      label: h.name || h.symbol,
      part: +h.value / total,
      item: h as Holding | undefined,
    }));
  if (holdings.length > 6)
    slices.push({
      label: "기타 " + (holdings.length - 6) + "종목",
      part: holdings.slice(6).reduce((n, h) => n + Number(h.value), 0) / total,
      item: undefined,
    });
  const pnl = holdings
    .filter((h) => h.profit != null)
    .sort((a, b) => Math.abs(+b.profit) - Math.abs(+a.profit))
    .slice(0, 6);
  const peak = Math.max(0.01, ...pnl.map((h) => Math.abs(+h.profit)));
  const format = new Intl.NumberFormat("ko-KR", {
    style: "currency",
    currency,
    signDisplay: "exceptZero",
  });
  let end = 0;
  const stops = slices
    .map((s, i) => {
      const start = end;
      end += s.part * 100;
      return palette[i] + " " + start + "% " + end + "%";
    })
    .join(",");
  return (
    <div className="mb-4">
      <div className="row mb-2">
        <strong>보유 주식 분석</strong>
        <div className="flex gap-2">
          {currencies.map((c) => (
            <button
              key={c}
              className={currency === c ? "badge" : "muted px-2"}
              aria-pressed={c === currency}
              onClick={() => set(c)}
            >
              {c === "KRW" ? "원화" : "달러"}
            </button>
          ))}
        </div>
      </div>
      <div className="insights">
        <section>
          <h2>
            평가액 비중 <small>{currency} · 현금 제외</small>
          </h2>
          <div className="weights">
            <div
              className="ring"
              style={{ background: "conic-gradient(" + stops + ")" }}
            >
              <div>
                <strong>{holdings.length}</strong>
                <small>보유 종목</small>
              </div>
            </div>
            <div>
              {slices.map((s, i) => (
                <button
                  key={i}
                  className="weight"
                  disabled={!s.item}
                  onClick={() => s.item && open(s.item)}
                >
                  <i style={{ background: palette[i] }} />
                  <span>{s.label}</span>
                  <b>{pct(s.part)}</b>
                </button>
              ))}
            </div>
          </div>
        </section>
        <section>
          <h2>
            종목별 평가손익 <small>절대금액 상위 6개</small>
          </h2>
          {pnl.map((h) => {
            const n = +h.profit;
            return (
              <button className="gain" key={h.symbol} onClick={() => open(h)}>
                <span>{h.name || h.symbol}</span>
                <span className="axis">
                  <i
                    style={{
                      width: (Math.abs(n) / peak) * 50 + "%",
                      [n >= 0 ? "left" : "right"]: "50%",
                      background: n > 0 ? "var(--red)" : "var(--blue)",
                    }}
                  />
                </span>
                <b className={n > 0 ? "up" : n < 0 ? "down" : "muted"}>
                  {format.format(n)}
                </b>
              </button>
            );
          })}
          {!pnl.length && <p>평가손익 정보가 없습니다.</p>}
        </section>
      </div>
    </div>
  );
}
