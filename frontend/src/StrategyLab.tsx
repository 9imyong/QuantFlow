import { principal, won } from "./performance";
import { useEffect, useState } from "react";
import { Button } from "./components/ui/button";
import type { Holding } from "./Toss";

const strategies = {
  trend: [
    "이동평균 추세",
    "종가가 이동평균 위면 보유하고, 아래이거나 같으면 현금으로 전환합니다.",
  ],
  breakout: [
    "고점 돌파",
    "이전 기간의 최고 종가를 돌파하면 매수하고 이동평균 아래에서 매도합니다.",
  ],
  reversion: [
    "평균회귀",
    "종가가 이동평균보다 3% 이상 낮으면 매수하고 평균을 회복하면 매도합니다.",
  ],
};
type Rule = keyof typeof strategies;
type Result = {
  gain: number;
  drawdown: number;
  trades: number;
  curve: number[];
  eligible: boolean;
  long: boolean;
};
type Config = {
  symbol: string;
  period: number;
  days: number;
  target: string;
  loss: string;
  fee: string;
};
type Trial = {
  id: number;
  name: string;
  symbol: string;
  adopted: Rule | "";
  config: Config;
  results: {
    start: string;
    end: string;
    benchmark: number;
    rules: Record<Rule, Result>;
  };
};
type Data = { selected: Trial[]; recent: Trial[] };
const pct = (x: number) => x.toFixed(2) + "%";
const tone = (x: number) => (x > 0 ? "up" : x < 0 ? "down" : "muted");

function Curve({ values }: { values: number[] }) {
  const low = Math.min(...values),
    range = Math.max(...values) - low || 1;
  const y = (v: number) => 95 - (90 * (v - low)) / range;
  return (
    <svg
      className="w-full"
      viewBox="0 0 220 100"
      role="img"
      aria-label="모의 누적 수익률 추이"
    >
      <path
        d={"M0 " + y(0) + " H220"}
        stroke="var(--muted)"
        strokeDasharray="3 3"
      />
      <polyline
        fill="none"
        stroke="var(--green)"
        strokeWidth="2"
        points={values
          .map((v, i) => [(220 * i) / (values.length - 1), y(v)].join(","))
          .join(" ")}
      />
    </svg>
  );
}

export function StrategyLab({
  initial,
  holdings,
  csrf,
}: {
  initial: string;
  holdings: Holding[];
  csrf: string;
}) {
  const [adding, setAdding] = useState(false);
  const [config, set] = useState<Config>({
    symbol: initial,
    days: 120,
    period: 20,
    target: "5",
    loss: "15",
    fee: "0.1",
  });
  const [data, update] = useState<Data>();
  const [trial, view] = useState<Trial>();
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  async function request(body?: object) {
    const response = await fetch("/api/strategies", {
      method: body ? "POST" : "GET",
      cache: "no-store",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: body ? JSON.stringify(body) : undefined,
    });
    const result = await response.json();
    if (!response.ok)
      throw Error(result.detail || "전략 요청을 처리할 수 없습니다.");
    return result;
  }
  useEffect(() => {
    let stale = false;
    request()
      .then((next: Data) => {
        if (!stale) {
          update(next);
          view(next.recent[0]);
        }
      })
      .catch(() => {
        if (!stale) fail("전략 내역을 불러오지 못했습니다.");
      });
    return () => {
      stale = true;
    };
  }, []);
  async function submit(body: Config | { id: number; adopted: Rule | "" }) {
    if (busy) return;
    wait(true);
    fail("");
    notify("");
    try {
      const next: Trial = await request(body);
      view(next);
      if ("adopted" in body)
        notify(
          next.name +
            (body.adopted
              ? " · " + strategies[body.adopted][0] + " 전략을 채택했습니다."
              : " 전략을 해제했습니다."),
        );
      update(await request());
    } catch (e) {
      fail(e instanceof Error ? e.message : "다시 조회해주세요.");
    } finally {
      wait(false);
    }
  }
  function adopt(t: Trial, rule: Rule | "") {
    const existing = data?.selected.find((a) => a.symbol === t.symbol);
    const question = rule
      ? t.name +
        " · " +
        strategies[rule][0] +
        (existing ? " 전략으로 교체할까요?" : " 전략을 채택할까요?")
      : t.name + " 전략을 해제할까요?";
    if (confirm(question)) void submit({ id: t.id, adopted: rule });
  }
  const active = data?.selected.find((a) => a.symbol === trial?.symbol);
  return (
    <>
      <p>
        토스 일봉으로 전략을 모의 테스트한 뒤 종목당 하나를 채택합니다. 채택한
        전략은 서버에 저장되며 실주문은 전송하지 않습니다.
      </p>
      {error && (
        <p role="alert" className="warning">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="accent">
          {notice}
        </p>
      )}
      <section className="mb-3">
        <h2>
          채택한 전략{" "}
          <span className="accent">{data?.selected.length ?? 0}</span>
        </h2>
        {data?.selected.length === 0 && (
          <p>
            채택한 전략이 없습니다. 모의 테스트에서 목표 수익률과 낙폭 기준을
            통과한 전략을 선택하세요.
          </p>
        )}
        {data?.selected.map((t) => {
          if (!t.adopted) return null;
          const r = t.results.rules[t.adopted];
          return (
            <div key={t.id} className="row flex-wrap py-2">
              <strong>
                {t.name} · {strategies[t.adopted][0]} {t.config.period}일
              </strong>
              <span className={tone(r.gain)}>
                모의 100만원 기준 {won((principal * r.gain) / 100, true)} ·{" "}
                {pct(r.gain)}
              </span>
              <small>
                {t.results.end} 기준 · {r.long ? "보유" : "현금"} 신호
              </small>
              <button
                onClick={() => {
                  view(t);
                  set(t.config);
                }}
              >
                결과 보기
              </button>
              <button
                className="accent"
                disabled={busy}
                onClick={() => submit(t.config)}
              >
                다시 테스트
              </button>
              <button disabled={busy} onClick={() => adopt(t, "")}>
                채택 해제
              </button>
            </div>
          );
        })}
      </section>
      {!adding && (
        <section className="mb-3">
          <h2>전략 추가</h2>
          <p>
            이동평균 추세·고점 돌파·평균회귀를 같은 기간에 비교하고 기준을
            통과한 전략을 채택하세요.
          </p>
          <Button onClick={() => setAdding(true)}>
            모의 테스트로 전략 추가
          </Button>
        </section>
      )}
      {adding && (
        <form
          className="mb-3"
          onSubmit={(e) => {
            e.preventDefault();
            void submit(config);
          }}
        >
          <h2>전략 모의 테스트</h2>
          <div className="grid grid-cols-2 lg:grid-cols-3 gap-x-4">
            <label>
              종목 코드
              <input
                list="held-symbols"
                maxLength={20}
                required
                pattern="[A-Z0-9.\-]+"
                value={config.symbol}
                onChange={(e) =>
                  set({
                    ...config,
                    symbol: e.target.value.trim().toUpperCase(),
                  })
                }
              />
            </label>
            <datalist id="held-symbols">
              {holdings.map((h) => (
                <option key={h.symbol} value={h.symbol}>
                  {h.name}
                </option>
              ))}
            </datalist>
            <label>
              테스트 기간
              <select
                value={config.days}
                onChange={(e) => set({ ...config, days: +e.target.value })}
              >
                {[30, 60, 120].map((n) => (
                  <option key={n} value={n}>
                    {n}거래일
                  </option>
                ))}
              </select>
            </label>
            <label>
              전략 기준 기간
              <select
                value={config.period}
                onChange={(e) => set({ ...config, period: +e.target.value })}
              >
                {[5, 10, 20, 40].map((n) => (
                  <option key={n} value={n}>
                    {n}일
                  </option>
                ))}
              </select>
            </label>
            {(["target", "loss", "fee"] as const).map((key, i) => (
              <label key={key}>
                {["목표 수익률", "허용 최대 낙폭", "편도 비용"][i]} (%)
                <input
                  type="number"
                  required
                  min="0"
                  max={[9999, 100, 10][i]}
                  step=".01"
                  value={config[key]}
                  onChange={(e) => set({ ...config, [key]: e.target.value })}
                />
              </label>
            ))}
          </div>
          <div className="row flex-wrap">
            <small>
              비용은 가정값입니다. 최신 일봉은 미완성 가능성이 있어 제외합니다.
            </small>
            <Button disabled={busy || !data}>
              {busy ? "처리 중…" : "모의 테스트 실행"}
            </Button>
          </div>
        </form>
      )}
      {trial && (
        <>
          <div className="row flex-wrap mb-2">
            <h2>
              {trial.name} · {trial.symbol} 테스트 결과
            </h2>
            <b>단순 보유 {pct(trial.results.benchmark)}</b>
          </div>
          <p>
            {trial.results.start} ~ {trial.results.end} · 기준{" "}
            {trial.config.period}일 · 목표 {trial.config.target}% · 허용 낙폭{" "}
            {trial.config.loss}% · 편도 비용 {trial.config.fee}%
          </p>
          <div className="grid gap-3 lg:grid-cols-3 mb-3">
            {(Object.keys(strategies) as Rule[])
              .sort(
                (a, b) =>
                  trial.results.rules[b].gain - trial.results.rules[a].gain,
              )
              .map((rule) => {
                const r = trial.results.rules[rule];
                const selected =
                  active?.id === trial.id && active.adopted === rule;
                return (
                  <section key={rule} className="flex flex-col">
                    <h2>{strategies[rule][0]}</h2>
                    <p className="grow">{strategies[rule][1]}</p>
                    <strong className={"text-2xl " + tone(r.gain)}>
                      {pct(r.gain)}
                    </strong>
                    <b className={tone(r.gain)}>
                      100만원 기준 {won((principal * r.gain) / 100, true)}
                    </b>
                    <Curve values={r.curve} />
                    <div className="row mb-2">
                      <span>최대 낙폭 {pct(r.drawdown)}</span>
                      <span>매매 {r.trades}회</span>
                    </div>
                    <p>
                      {!r.trades
                        ? "매매 없음"
                        : r.gain <= 0 || r.gain < +trial.config.target
                          ? "수익률 미달"
                          : r.drawdown > +trial.config.loss
                            ? "낙폭 초과"
                            : "채택 기준 통과"}
                    </p>
                    <Button
                      disabled={!r.eligible || selected || busy}
                      onClick={() => adopt(trial, rule)}
                    >
                      {selected
                        ? "채택 중"
                        : active
                          ? "전략 교체"
                          : "전략 채택"}
                    </Button>
                  </section>
                );
              })}
          </div>
          <p>
            전일 신호에 따라 다음 시가에 전액 매매하고 최종 보유분은 매도 비용을
            반영해 평가합니다. 소수점 수량을 가정하며 환율·배당·슬리피지는
            별도로 반영하지 않습니다.
          </p>
        </>
      )}
      <section>
        <h2>최근 테스트</h2>
        {data?.recent.map((t) => (
          <button
            className="row w-full py-2 flex-wrap"
            key={t.id}
            onClick={() => {
              view(t);
              set(t.config);
              notify("");
            }}
          >
            <b>
              {t.name} · {t.symbol}
            </b>
            <small>
              {t.results.start} ~ {t.results.end} · {t.config.period}일 기준
            </small>
            <span className="accent">결과 보기</span>
          </button>
        ))}
      </section>
    </>
  );
}
