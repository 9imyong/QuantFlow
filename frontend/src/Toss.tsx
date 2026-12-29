import { SafetyBar } from "./ResearchPanel";
import { Exchange } from "./Exchange";
import { StrategyDesk } from "./StrategyDesk";
import { ManualOrder, ManualHistory } from "./ManualOrder";
import { StrategyLab } from "./StrategyLab";
import { Search } from "lucide-react";
import { Navigation, pages } from "./Navigation";
import { type usePlans } from "./Automation";
import { Extras, Backtest } from "./Extras";
import { Allocation } from "./Allocation";
import { useEffect, useState, useMemo } from "react";
import type { UTCTimestamp } from "lightweight-charts";
import { Chart } from "./Chart";
import { Button } from "./components/ui/button";

export type Holding = {
  symbol: string;
  name: string;
  currency: string;
  quantity: string;
  price: string;
  average: string;
  value: string;
  profit: string;
  rate: string;
};
type Portfolio = {
  accounts: number;
  suffix: string;
  items: Holding[];
  cash: Record<string, string>;
  value: Record<string, string>;
  profit: Record<string, string>;
};
type Candle = {
  timestamp: string;
  openPrice: string;
  highPrice: string;
  lowPrice: string;
  closePrice: string;
  volume: string;
};
type Tick = {
  timestamp: string;
  price: string;
  open: number;
  high: number;
  low: number;
};
function minute(timestamp: string) {
  return (Math.floor(Date.parse(timestamp) / 60000) * 60 +
    9 * 3600) as UTCTimestamp;
}
type Quote = { timestamp: string; lastPrice: string; currency: string };
const money = (v: string, c: string) =>
  v == null
    ? "—"
    : Number(v).toLocaleString("ko-KR", {
        style: "currency",
        currency: c,
        maximumFractionDigits: c === "USD" ? 4 : 0,
      });
const color = (v: string) => (+v > 0 ? "up" : +v < 0 ? "down" : "muted");
function useRead<T>(path: string, seconds: number) {
  const [result, set] = useState<{
    path: string;
    data?: T;
    failed?: boolean;
    at?: Date;
  }>();
  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    async function load() {
      try {
        const res = await fetch("/api/toss/" + path, {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!res.ok) throw Error();
        const data = await res.json();
        if (!controller.signal.aborted) set({ path, data, at: new Date() });
      } catch {
        if (!controller.signal.aborted) set({ path, failed: true });
      }
      if (!controller.signal.aborted)
        timer = window.setTimeout(load, seconds * 1000);
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [path, seconds]);
  return result?.path === path ? result : undefined;
}

type Instrument = { symbol: string; name: string; market?: string };
const shortcuts: Record<string, string> = {
  "005930": "삼성전자",
  "000660": "SK하이닉스",
  AAPL: "애플",
  NVDA: "엔비디아",
};
function Market({
  ticket,
  symbol,
  light,
  name,
}: {
  symbol: string;
  light: boolean;
  name?: string;
  ticket?: { enabled: boolean; index: number; suffix: string; csrf: string };
}) {
  const stock = useRead<Instrument>("stock?symbol=" + symbol, 21600);

  const quote = useRead<Quote>("quote?symbol=" + symbol, 15);
  const chart = useRead<Candle[]>("chart?symbol=" + symbol, 30);
  const [tick, update] = useState<Tick>();
  const [ready, online] = useState(false);
  useEffect(() => {
    let stopped = false,
      timer: number,
      socket: WebSocket;
    function start() {
      socket = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/ws/toss/" +
          symbol,
      );
      socket.onmessage = (e) => {
        const frame = JSON.parse(e.data);
        if (frame.ready) online(true);
        else
          update((previous) => {
            const price = Number(frame.price);
            if (
              !previous ||
              minute(frame.timestamp) > minute(previous.timestamp)
            )
              return { ...frame, open: price, high: price, low: price };
            if (Date.parse(frame.timestamp) < Date.parse(previous.timestamp))
              return previous;
            return {
              ...frame,
              open: previous.open,
              high: Math.max(price, previous.high),
              low: Math.min(price, previous.low),
            };
          });
      };
      socket.onclose = () => {
        online(false);
        if (!stopped) timer = window.setTimeout(start, 15000);
      };
    }
    start();
    return () => {
      stopped = true;
      clearTimeout(timer);
      socket.close();
    };
  }, [symbol]);
  const q = quote?.data;
  const current =
    tick && (!q || Date.parse(tick.timestamp) > Date.parse(q.timestamp))
      ? tick
      : q && { timestamp: q.timestamp, price: q.lastPrice };
  const bars = useMemo(() => {
    const rows = (chart?.data ?? [])
      .map((c) => ({
        time: minute(c.timestamp),
        open: +c.openPrice,
        high: +c.highPrice,
        low: +c.lowPrice,
        close: +c.closePrice,
        volume: +c.volume,
      }))
      .sort((a, b) => a.time - b.time);
    const last = rows.at(-1);
    if (tick && last) {
      const time = minute(tick.timestamp);
      const price = +tick.price;
      if (
        time === last.time &&
        (!chart?.at || Date.parse(tick.timestamp) >= chart.at.getTime() - 1000)
      ) {
        last.high = Math.max(tick.high, last.high);
        last.low = Math.min(tick.low, last.low);
        last.close = price;
      } else if (time > last.time)
        rows.push({
          time,
          open: tick.open,
          high: tick.high,
          low: tick.low,
          close: price,
          volume: 0,
        });
    }
    return rows;
  }, [chart, tick]);
  return (
    <section>
      <div className="row flex-wrap">
        <h2>
          {stock?.data?.name ||
            name ||
            shortcuts[symbol] ||
            (stock?.failed ? "종목 정보 없음" : "종목 조회 중")}
          <small>
            {symbol} {stock?.data?.market}
          </small>
          <StarButton
            stock={{ symbol, name: stock?.data?.name || name || symbol }}
          />
          <span className="text-xl">
            {q && current ? money(current.price, q.currency) : "—"}
          </span>
        </h2>
        <span className={ready ? "accent" : "muted"}>
          {ready ? "● 실시간 체결 연결됨" : "15초 간격 시세 조회"}
        </span>
      </div>
      <p>
        1분봉 · 한국시간{" "}
        {current &&
          " · 최근 시세 " +
            new Date(current.timestamp).toLocaleString("ko-KR", {
              timeZone: "Asia/Seoul",
            })}
      </p>
      {ticket && q && current && (
        <ManualOrder
          key={symbol + ":" + ticket.index + ":" + ticket.suffix}
          {...ticket}
          symbol={symbol}
          currency={q.currency}
          last={current.price}
        />
      )}
      {quote?.failed && (
        <p role="alert">현재가 조회 실패 · 종목 코드를 확인하세요.</p>
      )}
      {bars.length ? (
        <Chart
          stock={{ bars }}
          light={light}
          label={symbol + " 1분봉과 거래량"}
        />
      ) : (
        <p>{chart ? "차트 데이터가 없습니다." : "차트 불러오는 중…"}</p>
      )}
      <small>거래량은 30초마다 갱신합니다.</small>
    </section>
  );
}

function Results({
  query,
  open,
}: {
  query: string;
  open: (stock: Instrument) => void;
}) {
  const result = useRead<{ items: Instrument[]; missing: string[] }>(
    "search?q=" + encodeURIComponent(query),
    3600,
  );
  if (!result) return <p role="status">국내·미국 종목 검색 중…</p>;
  if (!result.data)
    return <p role="alert">검색에 실패했습니다. 다시 검색해주세요.</p>;
  return (
    <section className="mb-3">
      <h2>“{query}” 검색 결과</h2>
      {result.data.missing.length > 0 && (
        <p>조회 지연 · {result.data.missing.join(", ")}</p>
      )}
      {!result.data.items.length && <p>일치하는 종목이 없습니다.</p>}
      {result.data.items.map((stock) => (
        <button
          className="stock row"
          key={stock.market + ":" + stock.symbol}
          onClick={() => open(stock)}
        >
          <span>
            {stock.name} <small>{stock.symbol}</small>
          </span>
          <span className="muted">{stock.market} ›</span>
        </button>
      ))}
    </section>
  );
}

export function Toss({
  manual,
  light,
  error,
  monitor,
  csrf,
}: {
  light: boolean;
  error: string;
  manual: boolean;
  monitor: ReturnType<typeof usePlans>;
  csrf: string;
}) {
  const [view, go] = useState(0);

  const [index, select] = useState(0);
  const [stock, choose] = useState<Instrument>({
    symbol: "005930",
    name: "삼성전자",
  });
  const { symbol } = stock;
  const [query, search] = useState("");
  const [input, type] = useState("");
  function navigate(i: number) {
    go(i);
    window.scrollTo(0, 0);
  }
  function open(item: Instrument) {
    search("");
    type("");
    choose(item);
    navigate(1);
  }
  const [fx, exchange] = useState<"KRW" | "USD" | null>(null);
  const account = useRead<Portfolio>("portfolio?index=" + index, 30);
  const p = account?.data;
  return (
    <div className="workspace">
      <Navigation live page={view} go={navigate} />
      <main className="content" style={{ maxWidth: 1440 }}>
        <SafetyBar csrf={csrf} />
        <div className="row mb-4 flex-wrap">
          <h1>{view === 1 ? "실시간 차트" : pages[view]}</h1>
          {[0, 1, 2, 6, 8].includes(view) && p && p.accounts > 1 && (
            <select
              aria-label="계좌 선택"
              style={{ width: "auto" }}
              value={index}
              onChange={(e) => select(+e.target.value)}
            >
              {Array.from({ length: p.accounts }, (_, i) => (
                <option key={i} value={i}>
                  토스증권 계좌 {i + 1}
                </option>
              ))}
            </select>
          )}
          {[0, 6].includes(view) && (
            <small>
              {account?.at &&
                account.at.toLocaleTimeString("ko-KR") + " 기준 · "}
              계좌 30초마다 갱신
            </small>
          )}
        </div>
        {error && <p role="alert">{error}</p>}
        {[0, 6].includes(view) &&
          (!p?.items ? (
            <p className="warning">
              {account?.failed
                ? "토스 계좌 조회 실패 · 30초 후 다시 시도합니다."
                : p
                  ? "조회 가능한 계좌가 없습니다."
                  : "계좌 불러오는 중…"}
            </p>
          ) : (
            <>
              <div className="stats">
                {["KRW", "USD"].map((c) => (
                  <section key={c}>
                    <p>{c} 주식 평가액</p>
                    <strong>{money(p.value[c.toLowerCase()], c)}</strong>
                    <div className={color(p.profit[c.toLowerCase()])}>
                      평가손익 {money(p.profit[c.toLowerCase()], c)}
                    </div>
                  </section>
                ))}
                {(["KRW", "USD"] as const).map((c) => (
                  <button
                    className="cash-card"
                    key={c}
                    onClick={() => exchange(c)}
                  >
                    <span className="muted block">{c} 현금 매수 가능액</span>
                    <strong>{money(p.cash[c], c)}</strong>
                    <span className="accent block text-sm">환전 계산기 ›</span>
                  </button>
                ))}
              </div>
              {fx && (
                <Exchange
                  initial={fx}
                  suffix={p.suffix}
                  cash={p.cash}
                  close={() => exchange(null)}
                />
              )}
              {view === 6 && <Allocation items={p.items} open={open} />}
              <section className="mb-3">
                <h2>
                  보유 종목 <span className="accent">{p.items.length}</span>
                </h2>
                {!p.items.length ? (
                  <p>보유 중인 종목이 없습니다.</p>
                ) : (
                  <div className="overflow-auto holdings">
                    <table className="whitespace-nowrap w-full">
                      <thead>
                        <tr>
                          {[
                            "종목",
                            "수량",
                            "평균 매수가",
                            "현재가",
                            "평가액",
                            "평가손익",
                            "수익률",
                          ].map((t) => (
                            <th key={t}>{t}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {p.items.map((h) => (
                          <tr
                            key={h.symbol}
                            className={symbol === h.symbol ? "selected" : ""}
                          >
                            <td>
                              <button
                                className="text-left font-semibold"
                                onClick={() => open(h)}
                              >
                                {h.name || shortcuts[h.symbol] || h.symbol}
                                <small>{h.symbol}</small>
                              </button>
                            </td>
                            <td>{h.quantity}</td>
                            <td>{money(h.average, h.currency)}</td>
                            <td>{money(h.price, h.currency)}</td>
                            <td>{money(h.value, h.currency)}</td>
                            <td className={color(h.profit)}>
                              {money(h.profit, h.currency)}
                            </td>
                            <td className={color(h.rate)}>
                              {h.rate == null
                                ? "—"
                                : (+h.rate * 100).toFixed(2) + "%"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </>
          ))}
        {(view === 2 || view === 3) && (
          <StrategyDesk
            key={view}
            manage={view === 3}
            csrf={csrf}
            index={index}
            suffix={p?.suffix || ""}
            go={navigate}
            choices={[stock, ...favorites(), ...(p?.items || [])]}
            monitor={monitor}
            legacy={
              <StrategyLab
                csrf={csrf}
                initial={symbol}
                holdings={p?.items || []}
              />
            }
          />
        )}
        {view === 8 && manual && <ManualHistory />}
        {view === 8 && <History index={index} open={open} />}
        {[9, 11, 12].includes(view) && (
          <Extras
            page={view}
            monitor={monitor}
            favorites={view === 9 ? favorites() : []}
          />
        )}
        {view === 10 && <Favorites open={open} />}
        {view === 4 && <LiveTest stock={stock} />}
        {[0, 1].includes(view) && (
          <>
            <form
              className="flex items-center gap-3 mb-3 flex-wrap"
              onSubmit={(e) => {
                e.preventDefault();
                if (!input.trim()) return;
                search(input.trim());
                navigate(1);
              }}
            >
              <Search size={18} className="muted" />
              <input
                type="search"
                value={input}
                onChange={(e) => {
                  type(e.target.value);
                  search("");
                }}
                required
                maxLength={40}
                aria-label="종목명 또는 코드"
                placeholder="삼성전자, 애플, AAPL"
                style={{ flex: "1 1 150px", minWidth: 0, margin: 0 }}
              />
              <Button>검색</Button>
              {query && (
                <button
                  type="button"
                  onClick={() => {
                    search("");
                    type("");
                  }}
                >
                  결과 닫기
                </button>
              )}
              <div className="flex gap-3 flex-wrap">
                {Object.entries(shortcuts).map(([code, name]) => (
                  <button
                    type="button"
                    key={code}
                    className={symbol === code ? "accent" : "muted"}
                    onClick={() => open({ symbol: code, name })}
                  >
                    {name} <small>{code}</small>
                  </button>
                ))}
              </div>
            </form>
            {query && (
              <div className="lookup">
                <Results query={query} open={open} />
              </div>
            )}
            {view === 1 && (
              <HeldStrip
                items={p?.items}
                failed={account?.failed}
                symbol={symbol}
                open={open}
              />
            )}
            <div className={view === 1 ? "market-desk" : ""}>
              {view === 1 && (
                <Leaders
                  initial={
                    p?.items.find((h) => h.symbol === symbol)?.currency ===
                      "USD" || /^[A-Z]/.test(symbol)
                      ? "US"
                      : "KR"
                  }
                  items={p?.items || []}
                  symbol={symbol}
                  open={open}
                />
              )}
              <div className="min-w-0">
                <Market
                  ticket={{
                    enabled: manual,
                    csrf,
                    index,
                    suffix: p?.suffix || "",
                  }}
                  key={symbol}
                  symbol={symbol}
                  name={stock.name}
                  light={light}
                />
                {view === 1 && <Depth symbol={symbol} />}
              </div>
            </div>
          </>
        )}
      </main>
    </div>
  );
}

type Level = { price: string; volume: string };
function Depth({ symbol }: { symbol: string }) {
  const book = useRead<{ asks: Level[]; bids: Level[]; currency: string }>(
    "book?symbol=" + symbol,
    5,
  );
  const trades = useRead<(Level & { timestamp: string; currency: string })[]>(
    "trades?symbol=" + symbol,
    5,
  );
  const levels = [
    ...(book?.data?.asks || [])
      .slice()
      .sort((a, b) => +a.price - +b.price)
      .slice(0, 5)
      .reverse(),
    ...(book?.data?.bids || [])
      .slice()
      .sort((a, b) => +b.price - +a.price)
      .slice(0, 5),
  ];
  const max = Math.max(1, ...levels.map((l) => +l.volume));
  return (
    <div className="insights mt-3">
      <section>
        <h2>
          호가 <small>5초 갱신</small>
        </h2>
        {levels.map((l, i) => {
          const ask = book?.data?.asks.includes(l);
          return (
            <div
              className={"row level " + (ask ? "down" : "up")}
              key={i}
              style={{ backgroundSize: (+l.volume / max) * 100 + "% 100%" }}
            >
              <span>{ask ? "매도" : "매수"}</span>
              <b>{money(l.price, book!.data!.currency)}</b>
              <small>{l.volume}주</small>
            </div>
          );
        })}
        {!levels.length && (
          <p>
            {book?.failed
              ? "호가 조회 실패"
              : book
                ? "표시할 호가가 없습니다."
                : "조회 중…"}
          </p>
        )}
      </section>
      <section>
        <h2>
          최근 시장 체결 <small>한국시간 · 5초 갱신</small>
        </h2>
        {trades?.data?.map((t, i) => (
          <div className="row py-2" key={i}>
            <small>
              {new Date(t.timestamp).toLocaleTimeString("ko-KR", {
                timeZone: "Asia/Seoul",
              })}
            </small>
            <b>{money(t.price, t.currency)}</b>
            {t.volume}주
          </div>
        ))}
        {!trades?.data?.length && (
          <p>
            {trades?.failed
              ? "체결 조회 실패"
              : trades
                ? "체결 정보가 없습니다."
                : "조회 중…"}
          </p>
        )}
      </section>
    </div>
  );
}

type TradeRow = {
  name: string;
  symbol: string;
  transactionTime: string;
  orderedAt: string;
  side: string;
  transactionType: string;
  quantity: string;
  currency: string;
  amount: string;
  orderAmount: string;
  price: string;
  filledPrice: string;
  settled: boolean;
  status: string;
};
const statuses: Record<string, string> = {
  PENDING: "대기",
  PARTIAL_FILLED: "부분 체결",
  FILLED: "체결",
  CANCELED: "취소",
  REJECTED: "거절",
  REPLACED: "정정",
};
function History({
  index,
  open,
}: {
  index: number;
  open: (s: Instrument) => void;
}) {
  const [tab, select] = useState("TRADES");
  const result = useRead<TradeRow[]>(
    "history?index=" + index + "&section=" + tab,
    30,
  );
  return (
    <section>
      <div className="flex gap-4 mb-4">
        {Object.entries({
          TRADES: "매매 내역",
          OPEN: "진행 중 주문",
          CLOSED: "종료 주문",
        }).map(([k, v]) => (
          <button
            key={k}
            className={tab === k ? "badge" : "muted"}
            onClick={() => select(k)}
          >
            {v}
          </button>
        ))}
      </div>
      <p>
        토스증권 제공 내역 · 한국시간 ·{" "}
        {tab === "TRADES"
          ? "미결제 우선, 결제 완료는 처리시각 기준 · 최대 100건"
          : tab === "OPEN"
            ? "진행 중인 주문"
            : "최근 100건"}
      </p>
      {!result?.data?.length ? (
        <p>
          {result?.failed
            ? "조회 실패 · 30초 후 다시 조회합니다."
            : result
              ? "해당 내역이 없습니다."
              : "조회 중…"}
        </p>
      ) : (
        <div className="overflow-auto holdings">
          <table>
            <thead>
              <tr>
                {["종목", "시각", "유형", "수량", "단가", "상태"].map((t) => (
                  <th key={t}>{t}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {result.data.map((r, i) => (
                <tr key={i}>
                  <td>
                    <button
                      disabled={!r.symbol}
                      onClick={() => open({ symbol: r.symbol, name: r.name })}
                    >
                      {r.name || r.symbol || "—"}
                      <small>{r.name && r.symbol}</small>
                    </button>
                  </td>
                  <td>
                    {new Date(r.transactionTime || r.orderedAt).toLocaleString(
                      "ko-KR",
                      { timeZone: "Asia/Seoul" },
                    )}
                  </td>
                  <td>
                    {(r.side || r.transactionType) === "BUY" ? "매수" : "매도"}
                  </td>
                  <td>{r.quantity ?? "—"}</td>
                  <td>{money(r.filledPrice ?? r.price, r.currency)}</td>
                  <td>
                    {r.status
                      ? statuses[r.status] || r.status
                      : r.settled
                        ? "결제 완료"
                        : "미결제"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function LiveTest({ stock }: { stock: Instrument }) {
  const result = useRead<Candle[]>("chart?symbol=" + stock.symbol, 60);
  return (
    <>
      <p>종목 검색이나 차트에서 선택한 종목으로 계산합니다.</p>
      {result?.data ? (
        <Backtest
          name={stock.name || stock.symbol}
          bars={[...result.data]
            .reverse()
            .slice(0, -1)
            .map((c) => ({ open: +c.openPrice, close: +c.closePrice }))}
        />
      ) : (
        <p>{result ? "차트 조회 실패" : "시세 불러오는 중…"}</p>
      )}
    </>
  );
}

function favorites(): Instrument[] {
  return JSON.parse(localStorage.qfStars || "[]");
}
function StarButton({ stock }: { stock: Instrument }) {
  const [saved, set] = useState(() =>
    favorites().some((s) => s.symbol === stock.symbol),
  );
  return (
    <button
      className="accent"
      onClick={() => {
        const list = favorites().filter((s) => s.symbol !== stock.symbol);
        if (!saved) list.push({ symbol: stock.symbol, name: stock.name });
        localStorage.qfStars = JSON.stringify(list);
        set(!saved);
      }}
    >
      {saved ? "★ 관심 해제" : "☆ 관심 추가"}
    </button>
  );
}
function Favorites({ open }: { open: (s: Instrument) => void }) {
  const list = favorites();
  return (
    <section>
      <h2>
        관심 종목 <small>이 브라우저에 저장</small>
      </h2>
      {!list.length && <p>차트에서 ☆ 관심 추가를 선택하세요.</p>}
      {list.map((s) => (
        <button key={s.symbol} className="stock row" onClick={() => open(s)}>
          {s.name} <small>{s.symbol}</small>
        </button>
      ))}
    </section>
  );
}

type Picker = { symbol: string; open: (item: Instrument) => void };
const percent = (rate: string) =>
  rate == null
    ? "—"
    : Number(rate).toLocaleString("ko-KR", {
        style: "percent",
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
        signDisplay: "exceptZero",
      });
function HeldStrip({
  items,
  failed,
  symbol,
  open,
}: Picker & { items?: Holding[]; failed?: boolean }) {
  return (
    <section className="owned mb-3" aria-label="내 보유 종목">
      <h2>
        내 보유 종목 <b className="accent">{items?.length}</b>
        <small>현재가 · 평가수익률</small>
      </h2>
      {items?.length ? (
        <div className="ticker-strip">
          {items.map((h) => (
            <button
              key={h.symbol}
              aria-pressed={symbol === h.symbol}
              onClick={() => open(h)}
            >
              <span className="row">
                <strong>{h.name || h.symbol}</strong>
                <small>{h.quantity}주</small>
              </span>
              <span className="row">
                {money(h.price, h.currency)}
                <b className={color(h.rate)}>{percent(h.rate)}</b>
              </span>
            </button>
          ))}
        </div>
      ) : (
        <small>
          {failed
            ? "보유 종목 조회 실패"
            : items
              ? "보유 종목이 없습니다."
              : "계좌 조회 중…"}
        </small>
      )}
    </section>
  );
}

type Ranking = {
  rankedAt: string | null;
  rankings: (Instrument & {
    rank: number;
    currency: string;
    price: { lastPrice: string; changeRate: string };
    tradingAmount: string;
    tradingVolume: string;
  })[];
};
const sorts = {
  amount: "거래대금",
  volume: "거래량",
  up: "상승률",
  down: "하락률",
};
function Leaders({
  initial,
  items,
  symbol,
  open,
}: Picker & { initial: string; items: Holding[] }) {
  const [country, market] = useState(initial);
  const [sort, order] = useState("amount");
  const response = useRead<Ranking>(
    "ranking?country=" + country + "&sort=" + sort,
    15,
  );
  const data = response?.data;
  const daily = sort === "up" || sort === "down";
  return (
    <section className="leaders" aria-label="시장 순위">
      <div className="row">
        <h2>시장 TOP 10</h2>
        <div className="flex gap-2">
          {["KR", "US"].map((c) => (
            <button
              key={c}
              aria-pressed={country === c}
              onClick={() => market(c)}
            >
              {c === "KR" ? "국내" : "미국"}
            </button>
          ))}
        </div>
      </div>
      <div className="row sort-tabs">
        {Object.entries(sorts).map(([id, label]) => (
          <button key={id} aria-pressed={sort === id} onClick={() => order(id)}>
            {label}
          </button>
        ))}
      </div>
      <p>
        {daily ? "1일 등락률" : "실시간 순위 · 전일 대비"}
        {data?.rankedAt &&
          " · " +
            new Date(data.rankedAt).toLocaleTimeString("ko-KR", {
              timeZone: "Asia/Seoul",
              hour: "2-digit",
              minute: "2-digit",
              hour12: false,
            }) +
            " KST"}
      </p>
      <div className="rank-list">
        {data?.rankings.map((r) => {
          const owned = items.some((h) => h.symbol === r.symbol);
          const measure =
            sort === "amount" ? +r.tradingAmount : +r.tradingVolume;
          return (
            <button
              key={r.symbol}
              className="rank-row"
              aria-pressed={r.symbol === symbol}
              onClick={() => open(r)}
            >
              <b className="muted">{r.rank}</b>
              <span className="min-w-0">
                <span className="flex items-center gap-1">
                  <strong className="truncate" title={r.name}>
                    {r.name}
                  </strong>
                  {owned && <small className="held-label">보유</small>}
                </span>
                <small>
                  {r.symbol}
                  {!daily &&
                    " · " +
                      measure.toLocaleString("ko-KR", {
                        notation: "compact",
                        maximumFractionDigits: 1,
                      }) +
                      (sort === "volume"
                        ? "주"
                        : r.currency === "USD"
                          ? "달러"
                          : "원")}
                </small>
              </span>
              <span className="text-right">
                {money(r.price.lastPrice, r.currency)}
                <small className={"block " + color(r.price.changeRate)}>
                  {percent(r.price.changeRate)}
                </small>
              </span>
            </button>
          );
        })}
      </div>
      {!data?.rankings.length && (
        <p role="status">
          {response?.failed
            ? "조회 실패 · 15초 후 재시도"
            : data
              ? "집계된 순위가 없습니다."
              : "순위 조회 중…"}
        </p>
      )}
    </section>
  );
}
