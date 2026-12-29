import { Allocation } from "./Allocation";
import { Backtest } from "./Extras";
import { useState } from "react";
import { ArrowUpRight, Star } from "lucide-react";
import { Chart } from "./Chart";
import { Button } from "./components/ui/button";
import { labels, maximum, money, type Snapshot, type Stock } from "./domain";

type Props = {
  page: number;
  data: Snapshot;
  go: (n: number) => void;
  send: (path: string, body: object) => Promise<void>;
  light: boolean;
  busy: boolean;
};
const tone = (x: number) => (x > 0 ? "up" : x < 0 ? "down" : "");
function Ticket({
  stock,
  data,
  send,
  busy,
}: Pick<Props, "data" | "send" | "busy"> & { stock: Stock }) {
  const [buy, change] = useState(true),
    [limit, setLimit] = useState(false);
  const [qty, count] = useState(1),
    [price, setPrice] = useState(stock.price);
  const [confirm, review] = useState(false);
  const held = data.positions.find((p) => p.code === stock.code)?.quantity ?? 0;
  const side = buy ? "BUY" : "SELL",
    verb = buy ? "매수" : "매도";
  const unit = limit ? price : stock.price;
  const max = maximum(side, Math.max(unit, stock.price), data.available, held);
  const pending = data.orders.some(
    (o) =>
      o.status === "UNKNOWN" ||
      (o.code === stock.code && ["OPEN", "PARTIAL"].includes(o.status)),
  );
  const blocked =
    busy ||
    pending ||
    data.halted ||
    qty < 1 ||
    qty > max ||
    !Number.isInteger(qty) ||
    !Number.isInteger(unit) ||
    unit <= 0;
  return (
    <section className="ticket">
      <h2>
        주문 입력 <small>{stock.name}</small>
      </h2>
      <div className="flex gap-1">
        {["매수", "매도"].map((v, i) => (
          <button
            key={v}
            className={v === verb ? (buy ? "red" : "blue") : ""}
            onClick={() => change(!i)}
          >
            {v}
          </button>
        ))}
      </div>
      <label>
        주문 유형
        <select
          value={limit ? "limit" : "market"}
          onChange={(e) => setLimit(e.target.value === "limit")}
        >
          <option value="market">시장가</option>
          <option value="limit">지정가</option>
        </select>
      </label>
      {limit && (
        <label>
          지정가 (원)
          <input
            type="number"
            min="1"
            value={price || ""}
            onChange={(e) => setPrice(+e.target.value)}
          />
        </label>
      )}
      <label>
        수량 (주)
        <input
          type="number"
          min="1"
          value={qty || ""}
          onChange={(e) => count(+e.target.value)}
        />
      </label>
      <p>
        최대 {max}주 · 잔고 {held}주
      </p>
      <div className="row my-4">
        예상 금액 <b>{money(unit * qty)}원</b>
      </div>
      <Button
        className={"w-full " + (buy ? "red" : "blue")}
        disabled={blocked}
        onClick={() => review(true)}
      >
        {verb} 주문
      </Button>
      <small>
        {pending
          ? "미체결 또는 미확인 주문 확인 필요"
          : "샘플 체결 한도 10주 · 비용 0원"}
      </small>
      {confirm && (
        <div className="shade">
          <section role="dialog" aria-modal="true" className="space-y-4">
            <h2>모의 주문 확인</h2>
            <b>
              {stock.name} {qty}주 {verb}
            </b>
            <p>
              {limit ? "지정가" : "시장가"} · 예상 {money(unit * qty)}원
            </p>
            <div className="flex gap-2">
              <Button variant="outline" onClick={() => review(false)}>
                돌아가기
              </Button>
              <Button
                disabled={blocked}
                onClick={() => {
                  review(false);
                  void send("orders", {
                    key: crypto.randomUUID(),
                    code: stock.code,
                    side,
                    quantity: qty,
                    limit: limit ? price : null,
                  });
                }}
              >
                모의 주문 확정
              </Button>
            </div>
          </section>
        </div>
      )}
    </section>
  );
}
export function Terminal({ data, page, go, send, light, busy }: Props) {
  const [code, select] = useState("005930"),
    [query, search] = useState("");
  const stock = (id: string) => data.market.find((s) => s.code === id)!;
  const s = stock(code);
  const trading = page === 1;
  const gain = data.positions.reduce((n, p) => n + p.value - p.cost, 0);
  const filtered = data.market.filter((x) =>
    (x.code + x.name).toLowerCase().includes(query.toLowerCase()),
  );
  const stats = (
    <div className="stats">
      {Object.entries({
        "총 평가자산": data.equity,
        예수금: data.cash,
        "주문 가능": data.available,
        평가손익: gain,
      }).map(([label, value]) => (
        <section key={label}>
          <p>{label}</p>
          <strong className={label === "평가손익" ? tone(value) : ""}>
            {value > 0 && label === "평가손익" ? "+" : ""}
            {money(value)}
            <small> 원</small>
          </strong>
        </section>
      ))}
    </div>
  );
  const watch = (
    <section>
      <h2>
        <Star className="accent" size={16} />
        관심 종목
      </h2>
      <input
        type="search"
        aria-label="종목 검색"
        placeholder="종목명 또는 코드"
        value={query}
        onChange={(e) => search(e.target.value)}
      />
      {!filtered.length && <p>일치하는 종목이 없습니다.</p>}
      {filtered.map((x) => (
        <button
          key={x.code}
          className={"stock row " + (code === x.code ? "selected" : "")}
          onClick={() => {
            select(x.code);
            if (page === 10) go(1);
          }}
        >
          <span>
            {x.name}
            <small>{x.code}</small>
          </span>
          <span>
            {money(x.price)}
            <small className={tone(x.change)}>
              {x.change > 0 ? "+" : ""}
              {x.change.toFixed(2)}%
            </small>
          </span>
        </button>
      ))}
    </section>
  );
  const chart = (
    <section>
      <div className="row mb-2">
        <h2>
          {s.name}
          <small>{code} · 1분</small>
        </h2>
        {!trading && (
          <Button onClick={() => go(1)}>
            거래하기 <ArrowUpRight />
          </Button>
        )}
      </div>
      <strong className="text-2xl">
        {money(s.price)}{" "}
        <span className={"text-sm " + tone(s.change)}>
          {s.change > 0 ? "+" : ""}
          {s.change}%
        </span>
      </strong>
      <Chart stock={s} light={light} />
      <small>
        고정 샘플 ·{" "}
        <a href="https://www.tradingview.com/" rel="noreferrer" target="_blank">
          TradingView Lightweight Charts™
        </a>
      </small>
    </section>
  );
  const book = (
    <section>
      <h2>샘플 호가</h2>
      {[4, 3, 2, 1, 0, -1, -2, -3, -4].map((i) => (
        <div
          className={"row level " + tone(i * -1)}
          key={i}
          style={{ backgroundSize: 20 + (((7 + i) * 33) % 80) + "% 100%" }}
        >
          <b>{money(s.price + 100 * i)}</b>
          <small>
            {i === 0 ? "현재가" : money(10 + Math.abs(i * 73 + 62)) + "주"}
          </small>
        </div>
      ))}
    </section>
  );
  const holdings = (
    <section>
      <h2>
        보유 종목 <small>{data.positions.length}</small>
      </h2>
      {!data.positions.length ? (
        <p>보유 종목이 없습니다.</p>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "종목",
                  "수량",
                  "평균 단가",
                  "평가금액",
                  "평가손익",
                  "자산 비중",
                ].map((t) => (
                  <th key={t}>{t}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.positions.map((p) => (
                <tr key={p.code}>
                  <td>
                    <button
                      onClick={() => {
                        select(p.code);
                        go(1);
                      }}
                    >
                      {stock(p.code).name}
                    </button>
                  </td>
                  <td>{p.quantity}주</td>
                  <td>{money(Math.round(p.cost / p.quantity))}</td>
                  <td>{money(p.value)}</td>
                  <td className={tone(p.value - p.cost)}>
                    {money(p.value - p.cost)}
                  </td>
                  <td>{((100 * p.value) / data.equity).toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
  const history = (
    <section>
      <h2>
        주문 및 체결 <small>최근 50건 및 미완료</small>
      </h2>
      {!data.orders.length ? (
        <p>아직 모의 주문이 없습니다.</p>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "종목",
                  "구분",
                  "주문가",
                  "체결 / 주문",
                  "체결가",
                  "상태",
                  "관리",
                ].map((t) => (
                  <th key={t}>{t}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.orders.map((o) => (
                <tr key={o.id}>
                  <td>
                    {stock(o.code).name}
                    <small>
                      {new Date(o.created).toLocaleTimeString("ko-KR")}
                    </small>
                  </td>
                  <td className={o.side === "BUY" ? "up" : "down"}>
                    {o.side === "BUY" ? "매수" : "매도"}
                  </td>
                  <td>{o.limit ? money(o.limit) : "시장가"}</td>
                  <td>
                    {o.fills.reduce((a, f) => a + f.quantity, 0)} / {o.quantity}
                  </td>
                  <td>
                    {o.fills.map((f) => money(f.price)).join(", ") || "—"}
                  </td>
                  <td title={o.events.map((e) => labels[e.status]).join(" → ")}>
                    {labels[o.status]}
                    <small>{o.reason}</small>
                  </td>
                  <td>
                    {["OPEN", "PARTIAL"].includes(o.status) && (
                      <Button
                        disabled={busy}
                        variant="outline"
                        size="sm"
                        onClick={() => void send("cancel", { id: o.id })}
                      >
                        잔량 취소
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
  if (page === 8) return history;
  if (page === 4)
    return (
      <div className="boards">
        {watch}
        <Backtest name={s.name + " · 샘플"} bars={s.bars} />
      </div>
    );
  if (page === 10) return watch;
  if (page === 6)
    return (
      <>
        {stats}
        <Allocation
          items={data.positions.map((h) => ({
            symbol: h.code,
            name: stock(h.code).name,
            currency: "KRW",
            value: String(h.value),
            profit: String(h.value - h.cost),
            price: String(stock(h.code).price),
            quantity: String(h.quantity),
            average: String(h.cost / h.quantity),
            rate: String(h.cost ? h.value / h.cost - 1 : 0),
          }))}
          open={(item) => {
            select(item.symbol);
            go(1);
          }}
        />
        {holdings}
      </>
    );
  if (page === 5)
    return (
      <>
        {stats}
        <section>
          <h2>내부 샘플 계좌</h2>
          <p>초기 예수금 1,000만원 · 삼성전자 25주 · SK하이닉스 10주</p>
          <Button onClick={() => go(1)}>모의 거래 시작</Button>
        </section>
        {history}
      </>
    );
  if (page !== 0 && !trading)
    return (
      <section>
        <h2>개발 예정</h2>
        <p>현재 버전은 샘플 시세와 모의 주문을 지원합니다.</p>
        <Button onClick={() => go(1)}>주식 거래로 이동</Button>
      </section>
    );
  return (
    <>
      {stats}
      <div className={"boards " + (trading ? "trading" : "")}>
        {watch}
        {chart}
        {trading && (
          <>
            {book}
            <Ticket key={code} {...{ stock: s, data, send, busy }} />
          </>
        )}
      </div>
      <div className="bottom">
        {holdings}
        {history}
      </div>
    </>
  );
}
