import { useEffect, useState } from "react";
import { Button } from "./components/ui/button";

type Summary = {
  automatic?: boolean;
  purpose?: string;
  id: string;
  name: string;
  symbol: string;
  side: string;
  currency: string;
  price: string;
  quantity: number;
  total: string;
  suffix: string;
  capacity: string;
  expires: string;
  status: string;
  detail: string;
  created: string;
};
type Props = {
  symbol: string;
  index: number;
  suffix: string;
  currency: string;
  last: string;
  csrf: string;
  enabled: boolean;
};
const state: Record<string, string> = {
  QUEUED: "전송 대기",
  SENDING: "전송 중",
  ACCEPTED: "접수 완료",
  REJECTED: "전송 차단 또는 거절",
  UNKNOWN: "결과 미확인",
};
const verb = (side: string) => (side === "BUY" ? "매수" : "매도");
const money = (s: string, c: string) =>
  Number(s).toLocaleString("ko-KR", {
    style: "currency",
    currency: c,
    maximumFractionDigits: c === "USD" ? 4 : 0,
  });
const url = "/api/manual-orders";
const pending = (o: Summary) =>
  ["QUEUED", "SENDING", "UNKNOWN"].includes(o.status);

export function ManualOrder({
  symbol,
  index,
  suffix,
  currency,
  last,
  csrf,
  enabled,
}: Props) {
  const [side, change] = useState("");
  const [price, setPrice] = useState(last);
  const [quantity, setQuantity] = useState("");
  const [percent, setPercent] = useState("");
  const [sizing, setSizing] = useState<{
    quantity: number;
    capacity: string;
    total: string;
    percent: number;
  }>();
  function resetSize() {
    setSizing(undefined);
    setQuantity("");
    fail("");
  }
  async function calculate(ratio: number) {
    if (
      busy ||
      !price ||
      Number(price) <= 0 ||
      !Number.isInteger(ratio) ||
      ratio < 1 ||
      ratio > 100
    )
      return;
    wait(true);
    resetSize();
    setPercent(String(ratio));
    try {
      const res = await fetch(url + "/size", {
        method: "POST",
        cache: "no-store",
        redirect: "error",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify({
          index,
          suffix,
          symbol,
          side,
          price,
          currency,
          percent: ratio,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        fail(data.detail || "주문 가능 정보를 확인하세요.");
        return;
      }
      setSizing({ ...data, percent: ratio });
      setQuantity(data.quantity ? String(data.quantity) : "");
    } catch {
      fail("수량 계산 실패 · 주문 가능 정보를 다시 확인하세요.");
    } finally {
      wait(false);
    }
  }
  const [draft, review] = useState<Summary>();
  const [result, set] = useState<Summary>();
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const [now, clock] = useState(Date.now);
  const [unknown, uncertain] = useState(false);
  useEffect(() => {
    if (!draft) return;
    clock(Date.now());
    const timer = window.setInterval(() => clock(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [draft]);
  useEffect(() => {
    if (!result || !pending(result) || result.status === "UNKNOWN") return;
    let stopped = false;
    let attempts = 0;
    let timer: number;
    async function poll() {
      try {
        const response = await fetch(url, { cache: "no-store" });
        if (!response.ok) throw Error();
        const rows: Summary[] = await response.json();
        const row = rows.find((r) => r.id === result?.id);
        if (stopped) return;
        if (row && row.status !== "QUEUED" && row.status !== "SENDING") {
          set(row);
          return;
        }
      } catch {
        /* Only status reads may be repeated. */
      }
      if (stopped) return;
      if (++attempts >= 25) {
        uncertain(true);
        return;
      }
      timer = window.setTimeout(poll, 1200);
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [result]);
  async function post(body: object, final = false) {
    if (busy) return;
    wait(true);
    fail("");
    try {
      const response = await fetch(url, {
        method: "POST",
        cache: "no-store",
        redirect: "error",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify(body),
      });
      if (final && response.status >= 500) throw Error();
      const row = await response.json();
      if (!response.ok) {
        fail(row.detail || "계좌와 주문 조건을 확인하세요.");
        if (final && response.status !== 403) review(undefined);
        return;
      }
      if (final) {
        review(undefined);
        change("");
        set(row);
      } else review(row);
    } catch {
      if (final) {
        review(undefined);
        change("");
        uncertain(true);
      } else fail("미리보기를 불러오지 못했습니다. 토스 연결을 확인하세요.");
    } finally {
      wait(false);
    }
  }
  const seconds = Math.max(
    0,
    Math.ceil((Date.parse(draft?.expires || "") - now) / 1000),
  );
  const locked =
    busy || !enabled || !suffix || unknown || !!(result && pending(result));
  return (
    <div className="manual mb-4">
      <div className="row flex-wrap">
        <b>
          {enabled ? "토스 실계좌 · 지정가" : "토스 조회 전용"}{" "}
          {suffix && "•••• " + suffix}
        </b>
        <div className="flex gap-2">
          {["BUY", "SELL"].map((s) => (
            <Button
              key={s}
              disabled={locked}
              className={s === "BUY" ? "red" : "blue"}
              onClick={() => {
                resetSize();
                setPrice(last);
                setPercent("");
                change(s);
                review(undefined);
                set(undefined);
                fail("");
              }}
            >
              {verb(s)}
            </Button>
          ))}
        </div>
      </div>
      {side && !draft && (
        <form
          key={side}
          className="mt-2"
          onSubmit={(e) => {
            e.preventDefault();
            const fields = new FormData(e.currentTarget);
            void post({
              index,
              symbol,
              suffix,
              side,
              price: fields.get("price"),
              quantity: Number(fields.get("quantity")),
            });
          }}
        >
          <h2>
            {symbol} 실계좌 {verb(side)}
          </h2>
          <div className="grid grid-cols-2 gap-3">
            <label>
              지정가 ({currency})
              <input
                required
                type="number"
                min={currency === "KRW" ? 1 : 0.0001}
                step={currency === "KRW" ? 1 : 0.0001}
                name="price"
                value={price}
                readOnly={busy}
                onChange={(e) => {
                  setPrice(e.target.value);
                  if (sizing) resetSize();
                }}
              />
            </label>
            <label>
              수량 (주)
              <input
                required
                type="number"
                min={1}
                step={1}
                max={1000000}
                name="quantity"
                value={quantity}
                readOnly={busy}
                onChange={(e) => {
                  setQuantity(e.target.value);
                  setSizing(undefined);
                  fail("");
                }}
                placeholder="정수 수량"
              />
            </label>
          </div>
          <fieldset disabled={locked} className="mb-3">
            <legend className="mb-2">
              {side === "BUY" ? "현금 매수 가능액" : "매도 가능 수량"} 기준
            </legend>
            <div className="flex gap-2 flex-wrap">
              {[10, 25, 50, 75, 100].map((n) => (
                <button
                  type="button"
                  key={n}
                  aria-pressed={sizing?.percent === n}
                  className={sizing?.percent === n ? "badge" : "muted"}
                  disabled={!(Number(price) > 0)}
                  onClick={() => calculate(n)}
                >
                  {n === 100 ? (side === "BUY" ? "전액" : "전량") : n + "%"}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2 mt-2">
              <input
                type="number"
                style={{ width: 100, margin: 0 }}
                aria-label="직접 입력 비율"
                min={1}
                max={100}
                step={1}
                value={percent}
                placeholder="1~100"
                onChange={(e) => {
                  setPercent(e.target.value);
                  resetSize();
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    void calculate(Number(percent));
                  }
                }}
              />
              <span>%</span>
              <button
                type="button"
                className="accent"
                disabled={
                  !Number.isInteger(+percent) ||
                  +percent < 1 ||
                  +percent > 100 ||
                  !(Number(price) > 0)
                }
                onClick={() => calculate(+percent)}
              >
                수량 계산
              </button>
            </div>
          </fieldset>
          {sizing && (
            <div role="status" className="scorecard">
              <small>
                {side === "BUY"
                  ? "현금 매수 가능 " + money(sizing.capacity, currency)
                  : "매도 가능 " + sizing.capacity + "주"}{" "}
                · {sizing.percent}%
              </small>
              {sizing.quantity ? (
                <div>
                  <b>
                    {sizing.quantity.toLocaleString("ko-KR")}주 ·{" "}
                    {money(sizing.total, currency)}
                  </b>
                  {sizing.quantity === 1000000 && <p>주문당 최대 100만 주</p>}
                </div>
              ) : (
                <p>선택한 비율로 주문할 수 있는 정수 수량이 1주 미만입니다.</p>
              )}
            </div>
          )}
          <p>지정가 기준으로 1주 미만은 버립니다. 세금·수수료 제외.</p>
          <p>
            당일 지정가 · 현재가 ±30% 이내 · 동일 종목 미체결 주문이 있으면
            제한됩니다.
          </p>
          <div className="row">
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                change("");
                fail("");
              }}
            >
              닫기
            </button>
            <Button disabled={locked || !quantity || !(Number(price) > 0)}>
              주문 미리보기
            </Button>
          </div>
        </form>
      )}
      {draft && (
        <form
          className="mt-2"
          onSubmit={(e) => {
            e.preventDefault();
            const password = new FormData(e.currentTarget).get("password");
            e.currentTarget.reset();
            void post({ confirm: draft.id, live: true, password }, true);
          }}
        >
          <h2 className="up">
            실제 {verb(draft.side)} 주문 확인 · {seconds}초
          </h2>
          <p>
            토스증권 •••• {draft.suffix} · {draft.name} ({draft.symbol})
          </p>
          <div className="row flex-wrap">
            <b>
              지정가 {money(draft.price, draft.currency)} × {draft.quantity}주
            </b>
            <strong>{money(draft.total, draft.currency)}</strong>
          </div>
          <p>
            세금·수수료 제외 ·{" "}
            {draft.side === "BUY"
              ? "현금 매수 가능 " + money(draft.capacity, draft.currency)
              : "매도 가능 " + draft.capacity + "주"}
          </p>
          <label>
            QuantFlow 로그인 비밀번호
            <input
              type="password"
              name="password"
              autoComplete="off"
              required
            />
          </label>
          <label className="mb-3">
            <input
              type="checkbox"
              style={{ width: "auto", margin: 0 }}
              required
            />{" "}
            이 주문 한 건을 실계좌에 전송합니다.
          </label>
          <div className="row">
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                review(undefined);
                fail("");
              }}
            >
              돌아가기
            </button>
            <Button
              className={side === "BUY" ? "red" : "blue"}
              disabled={locked || !seconds}
            >
              {seconds ? "실제 " + verb(side) + " 전송" : "확인 시간 만료"}
            </Button>
          </div>
        </form>
      )}
      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}
      {unknown ? (
        <p className="warning">
          결과 미확인 · 다시 전송하지 말고 토스증권 주문 내역을 확인하세요.
        </p>
      ) : (
        result && (
          <p role="status">
            {state[result.status]} · {result.detail}
          </p>
        )
      )}
    </div>
  );
}

export function ManualHistory() {
  const [rows, set] = useState<Summary[]>();
  const [failed, fail] = useState(false);
  useEffect(() => {
    let stopped = false;
    async function load() {
      try {
        const r = await fetch(url, { cache: "no-store" });
        if (!r.ok) throw Error();
        const data = await r.json();
        if (!stopped) {
          set(data);
          fail(false);
        }
      } catch {
        if (!stopped) fail(true);
      }
    }
    void load();
    const timer = setInterval(load, 10000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, []);
  if (failed) return <p>주문 전송 기록을 확인할 수 없습니다.</p>;
  if (!rows?.length) return null;
  return (
    <section className="mb-3">
      <h2>
        실계좌 주문 전송 기록 <small>전체 계좌 · 최근 10건</small>
      </h2>
      {rows.map((o) => (
        <div key={o.id} className="row flex-wrap mb-2">
          <small>
            {new Date(o.created).toLocaleString("ko-KR")} · •••• {o.suffix}
          </small>
          <b>
            {o.purpose === "TAKE"
              ? "자동 익절"
              : o.purpose === "EXIT"
                ? "자동 손절·추적"
                : o.automatic
                  ? "자동"
                  : "수동"}{" "}
            · {o.name} {verb(o.side)} {o.quantity}주 ×{" "}
            {money(o.price, o.currency)}
          </b>
          <span title={o.detail}>{state[o.status]}</span>
        </div>
      ))}
      <p>접수 이후 체결·취소는 아래 토스 주문 내역에서 확인하세요.</p>
    </section>
  );
}
