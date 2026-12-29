import { useEffect, useRef, useState } from "react";
import { Button } from "./components/ui/button";
type Plan = {
  id: number;
  code: string;
  side: string;
  quantity: number;
  rounds: number;
  interval: number;
  completed: number;
  status: string;
  due: string;
};
type State = {
  market: { code: string; price: number; name: string }[];
  halted: boolean;
  available: number;
  plans: Plan[];
  logs: {
    plan_id: number;
    code: string;
    side: string;
    quantity: number;
    status: string;
    created: string;
    reason: string;
  }[];
};
const won = (n: number) => n.toLocaleString("ko-KR") + "원";
const time = (s: string) =>
  new Date(s).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" });
const labels: Record<string, string> = {
  RUNNING: "실행 중",
  STOPPED: "중지",
  DONE: "완료",
  BLOCKED: "점검 필요",
  FILLED: "체결",
  REJECTED: "거절",
  UNKNOWN: "미확인",
};
const action = (side: string) => (side === "BUY" ? "매수" : "매도");

export function usePlans(user?: string) {
  const [state, set] = useState<State>();
  const [revision, refresh] = useState(0);
  const [failed, fail] = useState(false);
  const generation = useRef(0);
  useEffect(() => {
    set(undefined);
    fail(false);
  }, [user]);
  useEffect(() => {
    if (!user) return;
    const id = ++generation.current;
    let timer: number;
    async function poll() {
      try {
        const r = await fetch("/api/mock/plans", { cache: "no-store" });
        if (!r.ok) throw Error();
        const next = await r.json();
        if (generation.current === id) {
          set(next);
          fail(false);
        }
      } catch {
        if (generation.current === id) fail(true);
      }
      if (generation.current === id) timer = window.setTimeout(poll, 10000);
    }
    void poll();
    return () => {
      generation.current++;
      clearTimeout(timer);
    };
  }, [user, revision]);
  return { state, failed, refresh: () => refresh((n) => n + 1) };
}

type Preset = Pick<
  Plan,
  "code" | "side" | "quantity" | "rounds" | "interval"
> & { title: string };
export function Automation({
  manage = false,
  monitor,
  csrf,
}: {
  manage?: boolean;
  monitor: ReturnType<typeof usePlans>;
  csrf: string;
}) {
  const { state, failed, refresh } = monitor;
  const [presets, save] = useState<Preset[]>(() =>
    JSON.parse(localStorage.qfPlans || "[]"),
  );
  function persist(next: Preset[]) {
    localStorage.qfPlans = JSON.stringify(next);
    save(next);
  }
  const [title, rename] = useState("");
  const [code, pick] = useState("005930");
  const [side, direction] = useState("BUY");
  const [quantity, qty] = useState(1);
  const [rounds, count] = useState(3);
  const [interval, period] = useState(5);
  const [busy, wait] = useState(false);
  const [error, notify] = useState("");
  async function send(body: object) {
    wait(true);
    notify("");
    try {
      const r = await fetch("/api/mock/plans", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify(body),
      });
      if (!r.ok) {
        const problem = await r.json().catch(() => null);
        notify(
          problem?.detail || "요청을 처리하지 못했습니다. 상태를 확인하세요.",
        );
      }
    } catch {
      notify("통신 오류 · 실행 상태를 확인하세요.");
    } finally {
      refresh();
      wait(false);
    }
  }
  if (!state)
    return (
      <p>
        {failed ? "모의 계좌를 불러오지 못했습니다." : "모의 전략 불러오는 중…"}
      </p>
    );
  const stock = (c: string) => state.market.find((s) => s.code === c)!;
  const total = stock(code).price * rounds * quantity;
  const active = state.plans.filter((p) => p.status === "RUNNING");
  return (
    <>
      <div className="row mb-4 flex-wrap">
        <div>
          <b className="badge">MOCK · 분할 주문</b>　실행 중 {active.length}개
        </div>
        <Button
          className="stop"
          disabled={busy || !active.length}
          onClick={() => send({ stop: "all" })}
        >
          {manage ? "분할 전략 전체 중지" : "전략 전체 중지"}
        </Button>
      </div>
      <p>
        고정 샘플 가격으로 모의 계좌에서만 체결됩니다. 창을 닫거나 로그아웃해도
        예약한 회차까지 실행됩니다.
      </p>
      {(error || failed || state.halted) && (
        <p className="warning" role="alert">
          {error ||
            (failed ? "상태 갱신 지연" : "모의 계좌 긴급 중지 상태입니다.")}
        </p>
      )}
      {(manage || presets.length > 0) && (
        <section className="mb-3">
          <h2>
            내 분할 전략 <small>이 브라우저에 저장</small>
          </h2>
          {presets.map((p) => (
            <div className="row mb-2 flex-wrap" key={p.title}>
              <button
                className="accent"
                onClick={() => {
                  pick(p.code);
                  qty(p.quantity);
                  direction(p.side);
                  period(p.interval);
                  count(p.rounds);
                  rename(p.title);
                }}
              >
                {p.title} · 불러오기
              </button>
              <small>
                {stock(p.code).name} {action(p.side)} · {p.interval}분마다{" "}
                {p.quantity}주 × {p.rounds}
              </small>
              {manage && (
                <button
                  onClick={() =>
                    persist(presets.filter((item) => item.title !== p.title))
                  }
                >
                  삭제
                </button>
              )}
            </div>
          ))}
          {manage && (
            <p>
              아래 설정에서 전략을 저장하세요. 같은 이름으로 저장하면 기존
              설정을 갱신합니다.
            </p>
          )}
        </section>
      )}
      <div className="plan-grid mb-3">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (
              confirm(
                stock(code).name +
                  " " +
                  quantity +
                  "주씩 " +
                  rounds +
                  "회 모의 " +
                  action(side) +
                  "를 시작할까요?",
              )
            )
              void send({ code, side, quantity, rounds, interval });
          }}
        >
          <h2>분할 전략 설정</h2>
          {manage && (
            <div className="row mb-2">
              <input
                placeholder="전략 이름"
                aria-label="전략 이름"
                maxLength={40}
                value={title}
                onChange={(e) => rename(e.target.value)}
              />
              <button
                className="badge whitespace-nowrap"
                type="button"
                disabled={!title.trim()}
                onClick={(e) => {
                  if (e.currentTarget.form?.reportValidity()) {
                    persist([
                      {
                        title: title.trim(),
                        code,
                        rounds,
                        interval,
                        side,
                        quantity,
                      },
                      ...presets.filter((p) => p.title !== title.trim()),
                    ]);
                  }
                }}
              >
                전략 저장
              </button>
            </div>
          )}
          <label>
            종목
            <select value={code} onChange={(e) => pick(e.target.value)}>
              {state.market.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.name} · {won(s.price)}
                </option>
              ))}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-x-3">
            <label>
              방향
              <select value={side} onChange={(e) => direction(e.target.value)}>
                <option value="BUY">분할 매수</option>
                <option value="SELL">분할 매도</option>
              </select>
            </label>
            <label>
              주문 간격
              <select
                value={interval}
                onChange={(e) => period(+e.target.value)}
              >
                {[1, 5, 15, 60].map((n) => (
                  <option value={n} key={n}>
                    {n}분
                  </option>
                ))}
              </select>
            </label>
            <label>
              회당 수량
              <input
                required
                type="number"
                min={1}
                max={10}
                value={quantity || ""}
                onChange={(e) => qty(+e.target.value)}
              />
            </label>
            <label>
              반복 횟수
              <input
                required
                type="number"
                min={1}
                max={20}
                value={rounds || ""}
                onChange={(e) => count(+e.target.value)}
              />
            </label>
          </div>
          <div className="row mb-2">
            <span>총 {quantity * rounds}주</span>
            <strong>{won(total)}</strong>
          </div>
          <p>
            첫 주문 {interval}분 후 · 모의 주문 가능 {won(state.available)}
          </p>
          <Button
            disabled={
              busy ||
              failed ||
              state.halted ||
              active.some((p) => p.code === code)
            }
            className="w-full"
          >
            {active.some((p) => p.code === code)
              ? "동일 종목 실행 중"
              : manage
                ? "분할 전략 시작"
                : "모의 전략 시작"}
          </Button>
        </form>
        <section>
          <h2>
            전략 현황 <small>10초마다 갱신 · 한국시간</small>
          </h2>
          {!state.plans.length && <p>등록한 전략이 없습니다.</p>}
          <div className="scroll">
            {state.plans.map((p) => (
              <div key={p.id} className="mb-4">
                <div className="row">
                  <strong>
                    #{p.id} {stock(p.code).name} · {action(p.side)}
                  </strong>
                  <span className="accent">{labels[p.status]}</span>
                </div>
                <progress
                  style={{ width: "100%", accentColor: "var(--green)" }}
                  value={p.completed}
                  max={p.rounds}
                />
                <div className="row">
                  <small>
                    {p.interval}분마다 {p.quantity}주 · {p.completed}/{p.rounds}
                    회
                  </small>
                  {p.status === "RUNNING" && (
                    <button
                      disabled={busy}
                      className="up"
                      onClick={() => send({ stop: p.id })}
                    >
                      중지
                    </button>
                  )}
                </div>
                {p.status === "RUNNING" && (
                  <small>다음 주문 {time(p.due)}</small>
                )}
              </div>
            ))}
          </div>
        </section>
      </div>
      <section>
        <h2>
          자동매매 실행 기록 <small>최근 20건</small>
        </h2>
        {!state.logs.length && <p>아직 실행된 주문이 없습니다.</p>}
        {state.logs.map((l, i) => (
          <div className="row flex-wrap mb-2" key={i}>
            <small>{time(l.created)}</small>
            <span>
              #{l.plan_id} {stock(l.code).name} {l.quantity}주 {action(l.side)}
            </span>
            <b>
              {labels[l.status] || l.status} {l.reason}
            </b>
          </div>
        ))}
      </section>
    </>
  );
}
