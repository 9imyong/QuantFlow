import { ResearchPanel, type Experiment, type Unknown } from "./ResearchPanel";
import { Automation, type usePlans } from "./Automation";
import { summary, won, rate, color, principal } from "./performance";
import { useEffect, useState, type ReactNode } from "react";
type Stock = {
  symbol: string;
  name: string;
  englishName?: string;
  currency?: string;
};
const metrics = {
  marketReturn: "시장 수익률 (%)",
  marketAcceleration: "시장 가속도 (%p)",
  return: "종목 수익률 (%)",
  acceleration: "종목 가속도 (%p)",
  trend: "이평선 이격률 (%)",
  rsi: "RSI (단순)",
  breakout: "직전 최고 종가 대비 (%)",
};
type Condition = {
  metric: keyof typeof metrics;
  op: string;
  period: number | string;
  value: string;
};
const preset = (op: string): Condition[] =>
  (["marketReturn", "marketAcceleration", "return"] as const).map((metric) => ({
    metric,
    period: 5,
    op,
    value: "0",
  }));
const defaults = {
  stop: "3",
  take: "8",
  fraction: "50",
  trail: "3",
  cooldown: "1440",
  cap: "10",
};
type Risk = typeof defaults;
function RiskSummary({ risk }: { risk: Risk }) {
  return (
    <div className="scorecard">
      <b>위험 관리 · 종목당 최대 {risk.cap}%</b>
      <p>
        손절 {+risk.stop ? "−" + risk.stop + "%" : "꺼짐"} · 익절{" "}
        {+risk.take
          ? "+" + risk.take + "%에서 " + risk.fraction + "% 매도"
          : "꺼짐"}{" "}
        · 추적 매도 {+risk.trail ? "고점 대비 −" + risk.trail + "%" : "꺼짐"} ·
        재매수 대기 {risk.cooldown}분
      </p>
    </div>
  );
}
const example = {
  model: "custom",
  risk: undefined as Risk | undefined,
  interval: "1d",
  buy: preset("gt"),
  sell: preset("lt"),
  buyJoin: "all",
  sellJoin: "any",
  days: 60,
  fee: "0.1",
  target: "1",
  loss: "10",
};
type Result = {
  at: number;
  gain: number;
  drawdown: number;
  signal: string;
  start: string;
  end: string;
  eligible: boolean;
  trades: number;
  error?: string;
};
const sides = { BUY: "매수", SELL: "매도", BOTH: "매수·매도" };
type Run = {
  id: number;
  active: boolean;
  limits: {
    suffix: string;
    side: keyof typeof sides;
    quantity: number;
    KRW: number;
    USD: string;
  };
  symbols: string[];
  expires: string;
  notes: Record<string, string>;
  spent: Record<string, string>;
  reason: string;
  paused?: boolean;
  protectionUntil?: string;
  guards?: Record<
    string,
    { trigger: string; status: string; quantity: number }
  >;
  rationale?: Record<string, string>;
};
type Strategy = {
  paper?: Paper | null;
  id: number;
  revision: number;
  name: string;
  rules: typeof example;
  targets: Stock[];
  tests: Record<string, Result>;
  run: Run | null;
  experiments?: Experiment[];
  version?: number;
  cumulative?: {
    pending?: boolean;
    gains?: Record<string, string>;
    metrics?: Record<
      string,
      { realizedReturn: number; maxLoss: string; trades: number }
    >;
  };
};
type Data = {
  strategies: Strategy[];
  liveAvailable: boolean;
  unknown?: Unknown[];
};
type Save = (body: object) => Promise<void>;
type Props = {
  csrf: string;
  manage: boolean;
  choices: Stock[];
  index: number;
  suffix: string;
  legacy: ReactNode;
  monitor: ReturnType<typeof usePlans>;
  go: (view: number) => void;
};

function Editor({ item, save }: { item?: Strategy; save: Save }) {
  const [rules, set] = useState(item?.rules ?? example);
  const short = rules.interval === "5m";
  const [name, title] = useState(item?.name ?? "시장 가속도");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void save({ action: item ? "edit" : "create", rules, name });
      }}
    >
      <h2>{item ? "전략 수정" : "새 전략 · 시장 가속도 예시"}</h2>
      <label>
        전략 이름
        <input
          required
          maxLength={60}
          value={name}
          onChange={(e) => title(e.target.value)}
        />
      </label>
      <label>
        전략 유형
        <select
          value={rules.model ?? "custom"}
          onChange={(e) =>
            set({
              ...rules,
              model: e.target.value,
              interval: "1d",
              risk:
                e.target.value === "trend"
                  ? (rules.risk ?? { ...defaults, trail: "0", take: "0" })
                  : rules.risk,
            })
          }
        >
          <option value="custom">조건 조합</option>
          <option value="trend">지수 ETF · 월간 추세</option>
        </select>
      </label>
      <label>
        신호 주기
        <select
          disabled={rules.model === "trend"}
          value={rules.interval ?? "1d"}
          onChange={(e) => set({ ...rules, interval: e.target.value })}
        >
          <option value="1d">일봉</option>
          <option value="5m">5분봉 · 모의 전용</option>
        </select>
      </label>
      {short && !rules.risk && (
        <p>
          종목당 최대 10만 원 · 최대 5종목 · 손절 3% · 익절 8% · 고점 대비 3%
          추적 매도 · 당일 재진입 제한
        </p>
      )}
      {rules.model === "trend" ? (
        <p>
          국내 069500 또는 미국 SPY를 선택하세요. 월 첫 거래일에 직전 종가가
          200일선보다 2% 넘게 높으면 매수, 2% 넘게 낮으면 매도합니다.
        </p>
      ) : (
        <>
          <p>
            시장 기준은 코스피·코스닥 지수, 미국은 SPY입니다. 가속도는 최근 N개
            봉 수익률에서 직전 N개 봉 수익률을 뺀 값입니다. 매수와 매도가 동시에
            맞으면 관망합니다.
          </p>
          {(["buy", "sell"] as const).map((side) => {
            const join = side === "buy" ? "buyJoin" : "sellJoin";
            const rows = rules[side];
            function patch(i: number, edit: Partial<Condition>) {
              set({
                ...rules,
                [side]: rows.map((r, j) => (i === j ? { ...r, ...edit } : r)),
              });
            }
            return (
              <fieldset key={side} className="my-4">
                <legend>{side === "buy" ? "매수" : "매도"} 조건</legend>
                <select
                  aria-label={side + " 조건 결합"}
                  value={rules[join]}
                  onChange={(e) => set({ ...rules, [join]: e.target.value })}
                >
                  <option value="all">모두 충족 (AND)</option>
                  <option value="any">하나 이상 충족 (OR)</option>
                </select>
                {rows.map((r, i) => (
                  <div
                    key={i}
                    className="grid grid-cols-2 sm:grid-cols-[2fr_1fr_1fr_1fr_auto] gap-2 items-center"
                  >
                    <label>
                      지표
                      <select
                        value={r.metric}
                        onChange={(e) =>
                          patch(i, {
                            metric: e.target.value as Condition["metric"],
                          })
                        }
                      >
                        {Object.entries(metrics).map(([k, v]) => (
                          <option key={k} value={k}>
                            {v}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      {short ? "기간 (5분봉)" : "기간 (일)"}
                      <input
                        type="number"
                        required
                        min={2}
                        max={
                          short &&
                          r.metric.toLowerCase().includes("acceleration")
                            ? 17
                            : 35
                        }
                        value={r.period}
                        onChange={(e) => patch(i, { period: e.target.value })}
                      />
                    </label>
                    <label>
                      비교
                      <select
                        value={r.op}
                        onChange={(e) => patch(i, { op: e.target.value })}
                      >
                        <option value="gt">초과</option>
                        <option value="lt">미만</option>
                      </select>
                    </label>
                    <label>
                      기준값
                      <input
                        type="number"
                        required
                        step=".001"
                        min="-999"
                        max="999"
                        value={r.value}
                        onChange={(e) => patch(i, { value: e.target.value })}
                      />
                    </label>
                    <button
                      type="button"
                      disabled={rows.length === 1}
                      onClick={() =>
                        set({
                          ...rules,
                          [side]: rows.filter((_, j) => j !== i),
                        })
                      }
                    >
                      제거
                    </button>
                  </div>
                ))}
                <button
                  type="button"
                  className="accent"
                  disabled={rows.length >= 6}
                  onClick={() =>
                    set({ ...rules, [side]: [...rows, { ...rows[0] }] })
                  }
                >
                  + 조건 추가
                </button>
              </fieldset>
            );
          })}
        </>
      )}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-2">
        <label hidden={short}>
          백테스트 기간
          <select
            value={rules.days}
            onChange={(e) => set({ ...rules, days: Number(e.target.value) })}
          >
            {[30, 60, 120].map((d) => (
              <option key={d} value={d}>
                {d}거래일
              </option>
            ))}
          </select>
        </label>
        {(["fee", "target", "loss"] as const).map((k, i) => (
          <label key={k} hidden={short && i > 0}>
            {["편도 비용", "목표 수익률", "허용 최대 낙폭"][i]} (%)
            <input
              type="number"
              min="0"
              max={[10, 9999, 100][i]}
              required
              step=".01"
              value={rules[k]}
              onChange={(e) => set({ ...rules, [k]: e.target.value })}
            />
          </label>
        ))}
      </div>
      <fieldset className="scorecard">
        <label className="flex items-center gap-2 font-bold">
          <input
            type="checkbox"
            style={{ width: "auto", margin: 0 }}
            disabled={rules.model === "trend"}
            checked={!!rules.risk}
            onChange={(e) =>
              set({
                ...rules,
                risk: e.target.checked ? { ...defaults } : undefined,
              })
            }
          />
          전략별 위험 관리
        </label>
        {rules.risk ? (
          <>
            <p>
              {+rules.risk.stop > 0 &&
                +rules.risk.stop === +rules.risk.trail && (
                  <strong className="warning block">
                    손절과 추적 매도 기준이 겹칩니다. 둘 중 하나를 조정하세요.
                  </strong>
                )}
              아래 값은 조정 가능한 예시입니다. 손절·익절·추적 매도는 0이면
              꺼집니다. 최대 낙폭은 백테스트 통과 기준입니다.
            </p>
            <div className="grid grid-cols-2 lg:grid-cols-3 gap-3 mt-3">
              {(Object.keys(defaults) as (keyof Risk)[]).map((key, i) => (
                <label key={key}>
                  {
                    [
                      "손절 하락률 (%)",
                      "익절 상승률 (%)",
                      "익절 매도 비율 (%)",
                      "추적 하락률 (%)",
                      "재매수 대기 (분)",
                      "종목별 한도 (%)",
                    ][i]
                  }
                  <input
                    required
                    type="number"
                    min={[0, 0, 1, 0, 0, 1][i]}
                    max={[99, 999, 100, 99, 43200, 100][i]}
                    step={[0.01, 0.01, 1, 0.01, 1, 1][i]}
                    value={rules.risk![key]}
                    onChange={(e) =>
                      set({
                        ...rules,
                        risk: { ...rules.risk!, [key]: e.target.value },
                      })
                    }
                  />
                </label>
              ))}
            </div>
            <p>
              익절은 매수 후 한 번만 적용합니다. 손절과 추적 매도는 잔여분
              전체가 대상입니다. 종목별 매수 한도는 모의 원금 또는 실계좌에서
              승인한 통화별 누적 한도 기준입니다.
            </p>
          </>
        ) : (
          <p>
            {short
              ? "기존 5분봉 기본 규칙을 사용합니다."
              : "가격 기준 자동 청산을 사용하지 않습니다."}
          </p>
        )}
      </fieldset>
      <button className="badge">
        {item ? "수정 저장 · 테스트 초기화" : "전략 저장"}
      </button>
    </form>
  );
}

function Score({
  item,
  compact = false,
}: {
  item: Strategy;
  compact?: boolean;
}) {
  const rows = summary(
    Object.values(item.tests),
    item.rules.risk?.cap ? Number(item.rules.risk.cap) : 100,
  );
  if (!rows) return <small className="block">백테스트 없음</small>;
  if (compact)
    return (
      <span className={"block font-bold " + color(rows.profit)}>
        백테스트 {won(rows.profit, true)} · {rate(rows.gain)}
      </span>
    );
  return (
    <div className="scorecard">
      <small>백테스트 손익 · {item.rules.days}거래일</small>
      <div
        className={
          "flex flex-wrap gap-x-3 items-baseline " + color(rows.profit)
        }
      >
        <strong className="text-3xl">{won(rows.profit, true)}</strong>
        <b className="text-lg">{rate(rows.gain)}</b>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 my-3">
        <div>
          <small>시작 금액</small>
          <b>{won(principal)}</b>
        </div>
        <div>
          <small>최종 평가액</small>
          <b>{won(principal + rows.profit)}</b>
        </div>
        <div>
          <small>통과 종목</small>
          <b>
            {rows.passed} / {rows.count}개
          </b>
        </div>
        <div>
          <small>매매 횟수</small>
          <b>{rows.trades}회</b>
        </div>
      </div>
      <small>
        계산 가능한 {rows.count}종목에 각 {won(rows.allocation)}씩 배분 · 편도
        비용 {item.rules.fee}% 반영 · 환율 변동 제외
        {item.rules.risk && " · 위험 관리는 시가와 종가로만 근사 계산"}
        {rows.count < item.targets.length ? " · 조회 실패 종목 제외" : ""}
      </small>
    </div>
  );
}

function Realized({ run }: { run: Run }) {
  const [result, set] = useState<{
    message?: string;
    gains?: Record<string, string>;
  }>({});
  const [busy, wait] = useState(false);
  return (
    <div className="scorecard">
      <div className="row flex-wrap">
        <b>최근 실행 실현손익</b>
        <button
          className="accent"
          disabled={busy}
          onClick={async () => {
            wait(true);
            try {
              const res = await fetch("/api/rulesets?performance=" + run.id, {
                cache: "no-store",
              });
              const data = await res.json();
              if (!data.message && !data.gains) throw Error();
              set(data);
            } catch {
              set({ message: "체결 내역 조회 실패" });
            } finally {
              wait(false);
            }
          }}
        >
          {busy ? "조회 중…" : "토스 체결 조회"}
        </button>
      </div>
      {result.message && <p>{result.message}</p>}
      {Object.entries(result.gains || {}).map(([unit, value]) => (
        <strong key={unit} className={"text-2xl block " + color(Number(value))}>
          {Number(value).toLocaleString("ko-KR", {
            style: "currency",
            currency: unit,
            signDisplay: "exceptZero",
          })}
        </strong>
      ))}
      <small>
        같은 실행에서 매수·매도 체결이 확인된 수량 기준 · 세금과 수수료 차감 ·
        미매도 평가손익 제외
      </small>
    </div>
  );
}

type Paper = {
  analysis?: { declining: boolean; slope: number };
  weight?: number;
  interval?: string;
  active: boolean;
  started: number;
  ended?: number;
  targets: Stock[];
  positions: Record<
    string,
    {
      gain: number;
      trades: number;
      drawdown: number;
      note: string;
      exitReason?: string;
      at?: number;
      units: number;
    }
  >;
};
function PaperScore({
  paper,
  compact = false,
}: {
  paper: Paper;
  compact?: boolean;
}) {
  const list = Object.values(paper.positions);
  const divisor = paper.weight
    ? 1 / paper.weight
    : paper.interval === "5m"
      ? 10
      : list.length;
  const gain = list.reduce((a, p) => a + p.gain, 0) / divisor;
  const profit = (principal * gain) / 100;
  const stamp = (t: number) => new Date(t * 1000).toLocaleString("ko-KR");
  if (compact)
    return (
      <span className={"block font-bold " + color(profit)}>
        모의 {won(profit, true)} · {rate(gain)}
      </span>
    );
  return (
    <div className="scorecard">
      <small>
        모의 테스트 {paper.active ? "진행 중" : "종료"} · {stamp(paper.started)}{" "}
        시작
      </small>
      <p className={paper.analysis?.declining ? "warning" : ""}>
        {paper.analysis
          ? (paper.analysis.declining ? "성과 저하 감지" : "추세 분석") +
            " · 최근 20일 기울기 " +
            paper.analysis.slope +
            "%p/일"
          : "추세 분석 · 20일 표본 대기"}
      </p>
      <div className={"flex flex-wrap gap-3 items-baseline " + color(profit)}>
        <strong className="text-3xl">{won(profit, true)}</strong>
        <b className="text-lg">{rate(gain)}</b>
      </div>
      <div className="grid grid-cols-2 gap-3 my-3">
        <div>
          <small>시작 금액</small>
          <b>{won(principal)}</b>
        </div>
        <div>
          <small>평가액</small>
          <b>{won(principal + profit)}</b>
        </div>
      </div>
      {paper.targets.map((s) => {
        const p = paper.positions[s.symbol];
        return (
          <div key={s.symbol} className="outcome">
            <div className="row flex-wrap">
              <b>
                {s.name} · {s.symbol}
              </b>
              <strong className={color(p.gain)}>
                {won((principal * p.gain) / 100 / divisor, true)} ·{" "}
                {rate(p.gain)}
              </strong>
            </div>
            <small>
              {p.note}
              {p.exitReason && !p.note.includes(p.exitReason)
                ? " · 최근 " + p.exitReason
                : ""}{" "}
              · 매매 {p.trades}회 · 최대 낙폭 {p.drawdown.toFixed(2)}%
              {p.at ? " · 시세 " + stamp(p.at) : ""}
            </small>
          </div>
        );
      })}
      {paper.ended && (
        <small>{stamp(paper.ended)} 종료 · 마지막 평가액 기준</small>
      )}
    </div>
  );
}

function Assignment({
  forward,
  item,
  choices,
  save,
  live,
  available,
  index,
  suffix,
}: {
  item: Strategy;
  choices: Stock[];
  save: Save;
  forward: boolean;
  live: boolean;
  available: boolean;
  index: number;
  suffix: string;
}) {
  const [picked, pick] = useState<Stock[]>(
    live
      ? []
      : forward
        ? (item.paper?.targets ?? item.targets)
        : item.targets.length
          ? item.targets
          : (item.paper?.targets ?? []),
  );
  const [found, show] = useState<Stock[]>([]);
  const [msg, message] = useState("");
  const symbols = picked.map((x) => x.symbol);
  const [side, direction] = useState<keyof typeof sides>(
    item.rules.risk ? "BOTH" : "BUY",
  );
  const [amount, limit] = useState({
    quantity: "1",
    duration: "1",
    KRW: "",
    USD: "",
  });
  const allocation =
    !live && !forward
      ? (summary(
          Object.values(item.tests),
          item.rules.risk?.cap ? Number(item.rules.risk.cap) : 100,
        )?.allocation ?? 0)
      : 0;
  const approvals = (item.experiments ?? []).filter(
    (x) => x.status === "REVIEWED" && x.version__revision === item.version,
  );
  const candidates = live
    ? [
        ...new Map(
          approvals
            .flatMap(
              (x) =>
                x.policy.targets ??
                item.targets.filter((t) => x.symbols.includes(t.symbol)),
            )
            .map((t) => [t.symbol, t]),
        ).values(),
      ]
    : [];
  const review = approvals.find(
    (x) => [...x.symbols].sort().join(",") === [...symbols].sort().join(","),
  );
  const run = item.run;
  const short = item.rules.interval === "5m";
  const maxStocks = short ? 5 : 10;
  const locked = forward ? !!item.paper?.active : !!run?.active;
  function chip(s: Stock) {
    const yes = symbols.includes(s.symbol);
    return (
      <button
        type="button"
        key={s.symbol}
        aria-pressed={yes}
        className={yes ? "badge" : "muted"}
        disabled={locked || (!yes && picked.length >= maxStocks)}
        onClick={() =>
          pick(
            yes ? picked.filter((x) => x.symbol !== s.symbol) : [...picked, s],
          )
        }
      >
        {yes ? "✓ " : "＋ "}
        {s.name} · {s.symbol}
      </button>
    );
  }
  return (
    <>
      <h2>{item.name}</h2>
      {item.rules.risk && <RiskSummary risk={item.rules.risk} />}
      {live && !run && <p>실계좌 자동 실행 내역이 없습니다.</p>}
      {live && run && (
        <section className="my-3">
          <h2>
            {locked ? "자동 실행 중" : "최근 실행 종료"} · ••••{" "}
            {run.limits.suffix}
          </h2>
          <p>
            {sides[run.limits.side]} · 회당 {run.limits.quantity}주 · 만료{" "}
            {new Date(run.expires).toLocaleString()}
          </p>
          <Realized key={run.id} run={run} />
          <p>
            누적 매수액 / 한도 · ₩{run.spent.KRW || 0} / {run.limits.KRW} · $
            {run.spent.USD || 0} / {run.limits.USD}
          </p>
          {run.symbols.map((s) => (
            <p key={s}>
              {s} · {run.notes[s] || "평가 대기"}
              <small className="block">
                보호{" "}
                {run.guards?.[s]?.status === "WATCHING"
                  ? "감시 중 · " +
                    run.guards[s].quantity +
                    "주 · " +
                    run.guards[s].trigger
                  : (run.guards?.[s]?.status ?? "등록 확인 전")}{" "}
                · {run.rationale?.[s] ?? "매수 기록 없음"}
              </small>
            </p>
          ))}
          {run.protectionUntil && (
            <p>
              보호 종료 · {new Date(run.protectionUntil).toLocaleString()}{" "}
              {run.paused && " · 보호 전용"}
            </p>
          )}
          {run.reason}
          {locked && !run.paused && (
            <button onClick={() => save({ action: "pause" })}>
              신규 매수 중지 · 보호 유지
            </button>
          )}
          {locked && (
            <button
              className="badge"
              onClick={() =>
                confirm(
                  "보호매도까지 중지합니다. 접수된 일반·조건 주문은 유지됩니다. 계속할까요?",
                ) && save({ action: "stop" })
              }
            >
              자동 실행 중지
            </button>
          )}
        </section>
      )}
      {forward && (
        <>
          {item.paper && <PaperScore paper={item.paper} />}
          {locked && (
            <button
              className="badge"
              onClick={() => save({ action: "stopTest" })}
            >
              모의 테스트 종료
            </button>
          )}
          <p>
            {item.rules.risk
              ? "모의 원금 100만 원 · 종목별 한도와 균등 배분 중 작은 금액을 적용합니다. 정규장에 약 1분 간격으로 관측한 가격을 사용합니다."
              : short
                ? "5분봉 모의 전용 · 당일 정규장 봉이 충분히 쌓이면 신호를 평가합니다. 가상 원금 100만 원 중 종목당 최대 10만 원, 손절 3% · 익절 8% · 고점 대비 3% 추적 매도. 약 1분마다 가격 확인, 당일 재진입 제한."
                : "가상 원금 100만 원을 균등 배분해 0%에서 시작합니다. 정규장에 약 1분마다 전 거래일 신호를 확인하고 시작 후 시세로만 모의 매매합니다."}{" "}
            편도 비용 {item.rules.fee}% · 환율 변동 제외
          </p>
        </>
      )}
      {!live && !forward && item.targets.length > 0 && <Score item={item} />}
      {item.rules.model === "trend" ? (
        <p>월 첫 거래일 · 전일 종가와 200일선 비교 · ±2% 이내 유지</p>
      ) : (
        <details className="my-3">
          <summary className="cursor-pointer">매수·매도 조건 보기</summary>
          {(["buy", "sell"] as const).map((s) => (
            <p key={s}>
              <b>{s === "buy" ? "매수" : "매도"} </b>
              {item.rules[s]
                .map(
                  (c) =>
                    metrics[c.metric] +
                    " " +
                    c.period +
                    (short ? "봉 (5분) " : "일 ") +
                    (c.op === "gt" ? ">" : "<") +
                    " " +
                    Number(c.value),
                )
                .join(
                  (s === "buy" ? item.rules.buyJoin : item.rules.sellJoin) ===
                    "all"
                    ? " 그리고 "
                    : " 또는 ",
                )}
            </p>
          ))}
        </details>
      )}
      {!live && !forward && (
        <>
          <h3 className="mt-4">
            종목별 백테스트 손익 · 목표 {item.rules.target}% 이상 · 낙폭{" "}
            {item.rules.loss}% 이하
          </h3>
          {!item.targets.length && <p>백테스트에서 종목을 먼저 적용하세요.</p>}
          {item.targets.map((s) => {
            const t = item.tests[s.symbol];
            const stale = t?.eligible && Date.now() / 1000 - t.at > 86400;
            return (
              <div className="outcome" key={s.symbol}>
                <b>
                  {s.name} · {s.symbol}
                </b>{" "}
                <small>
                  {s.englishName} {s.currency}
                </small>
                {!t || t.error ? (
                  <p>{t?.error || "재테스트 필요"}</p>
                ) : (
                  <>
                    <div className={"text-lg font-bold " + color(t.gain)}>
                      {won((allocation * t.gain) / 100, true)} · {rate(t.gain)}
                    </div>
                    <small>
                      {t.eligible ? "통과" : "미통과"} · 최대 낙폭{" "}
                      {t.drawdown.toFixed(2)}% · 매매 {t.trades}회
                    </small>
                    <p>
                      {stale && "참고 결과 · 24시간 경과 · "}
                      {t.start} ~ {t.end} · 마지막 신호{" "}
                      {t.signal === "BUY"
                        ? "매수"
                        : t.signal === "SELL"
                          ? "매도"
                          : "관망"}
                    </p>
                  </>
                )}
              </div>
            );
          })}
        </>
      )}{" "}
      {!live && !locked && (
        <>
          <form
            className="flex gap-3 items-center my-3"
            onSubmit={async (e) => {
              e.preventDefault();
              const q = new FormData(e.currentTarget).get("q");
              message("검색 중…");
              try {
                const res = await fetch(
                  "/api/toss/search?q=" + encodeURIComponent(String(q)),
                );
                if (!res.ok) throw Error();
                const list = (await res.json()).items;
                show(list);
                message(list.length ? "" : "검색 결과 없음");
              } catch {
                message("종목 검색 실패");
              }
            }}
          >
            <input name="q" placeholder="종목명 또는 티커 검색" required />
            <button className="badge shrink-0">검색</button>
          </form>
          <p>{msg}</p>
          <div className="flex gap-3 flex-wrap">
            {Array.from(
              new Map(
                [...found, ...choices].map((x) => [x.symbol, x]),
              ).values(),
            ).map(chip)}
          </div>
          <h3 className="my-3">
            선택 종목 {picked.length} / {maxStocks}
          </h3>
          <div className="flex flex-wrap gap-2">{picked.map(chip)}</div>
          <button
            className="badge my-4"
            disabled={!picked.length}
            onClick={() => {
              if (
                !forward ||
                !item.paper ||
                confirm("이전 모의 결과를 초기화하고 0%에서 다시 시작할까요?")
              )
                void save({ action: forward ? "test" : "backtest", symbols });
            }}
          >
            {forward
              ? item.paper
                ? "0%로 다시 시작"
                : "모의 테스트 시작"
              : "백테스트 실행"}
          </button>
          {!forward && (
            <p>
              최신 봉 제외 · 전일 신호로 다음 시가에 전액 진입·청산 · 편도{" "}
              {item.rules.fee}% 비용 반영. 실제 체결 조건과 다릅니다.
            </p>
          )}
        </>
      )}
      {!live && !forward && !short && (
        <ResearchPanel
          trend={item.rules.model === "trend"}
          experiments={item.experiments ?? []}
          symbols={symbols}
          save={save}
        />
      )}
      {locked && !live && !forward && (
        <p>실제 거래에서 중지 후 종목을 변경할 수 있습니다.</p>
      )}
      {live &&
        !locked &&
        (!available || !suffix ? (
          <p>자동 주문 설정 또는 계좌 연결을 확인하세요.</p>
        ) : (
          <>
            <h3 className="mt-4">실계좌 주문 대상 · •••• {suffix}</h3>
            {candidates.length ? (
              <>
                <p>자동 주문할 종목을 선택하세요.</p>
                <div className="flex flex-wrap gap-3 my-3">
                  {candidates.map(chip)}
                </div>
              </>
            ) : (
              <p>표본 외 검증과 안전 심사를 마친 종목이 없습니다.</p>
            )}
            {review && picked.length > 0 && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  const fields = new FormData(form);
                  const password = fields.get("password");
                  form.reset();
                  void save({
                    action: "enable",
                    confirmed: true,
                    experiment: review?.id,
                    riskConfirmed: !!item.rules.risk,
                    replaceConfirmed: true,
                    accountRisk: Object.fromEntries(
                      [
                        "exposure",
                        "dailyLoss",
                        "positions",
                        "consecutive",
                        "drawdown",
                      ].map((k) => [k, fields.get(k)]),
                    ),
                    password,
                    symbols,
                    limits: {
                      ...amount,
                      protectionEnd: fields.get("protectionEnd"),
                      KRW: amount.KRW || 0,
                      USD: amount.USD || 0,
                      index,
                      suffix,
                      side,
                    },
                  });
                }}
              >
                <label>
                  거래 방향
                  <select
                    disabled={!!item.rules.risk}
                    value={side}
                    onChange={(e) =>
                      direction(e.target.value as keyof typeof sides)
                    }
                  >
                    {Object.entries(sides).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="grid grid-cols-2 gap-3">
                  {(["quantity", "duration", "KRW", "USD"] as const).map(
                    (k, i) =>
                      i < 2 || picked.some((s) => s.currency === k) ? (
                        <label key={k}>
                          {
                            [
                              "회당 주식 수",
                              "실행 기간 (일)",
                              "누적 한도 (원)",
                              "누적 한도 (달러)",
                            ][i]
                          }
                          <input
                            type="number"
                            required
                            min={i === 3 ? 0.01 : 1}
                            step={i === 3 ? 0.01 : 1}
                            max={[10000, 30, 100000000, 100000][i]}
                            value={amount[k]}
                            onChange={(e) =>
                              limit({ ...amount, [k]: e.target.value })
                            }
                          />
                        </label>
                      ) : null,
                  )}
                </div>
                <label>
                  보호 종료일 · 거래 시장 현지 날짜
                  <input name="protectionEnd" required type="date" />
                </label>
                <div className="grid grid-cols-2 gap-3">
                  {[
                    "exposure",
                    "dailyLoss",
                    "positions",
                    "consecutive",
                    "drawdown",
                  ].map((k, i) => (
                    <label key={k}>
                      {
                        [
                          "계좌 총노출 (원)",
                          "일일 손실 한도 (원)",
                          "최대 종목 수",
                          "연속 손실 제한",
                          "계좌 낙폭 제한 (%)",
                        ][i]
                      }
                      <input type="number" name={k} min={1} required />
                    </label>
                  ))}
                </div>
                <p className="warning">
                  종목별 하루 한 번 매수하며, 매수 한도와 별도로 보유분
                  보호매도를 허용합니다. 승인한 실행이 끝나면 별도 종료일까지
                  보호만 유지합니다. 토스 조건주문은 국내 정규장 또는 미국 거래
                  가능 시간에 발동하며 체결 가격은 보장되지 않습니다. 정지해도
                  접수 주문은 남습니다.
                </p>
                <div key={JSON.stringify([symbols, side, amount])}>
                  <label>
                    <input style={{ width: "auto" }} type="checkbox" required />{" "}
                    실계좌 •••• {suffix}에서 {symbols.join(", ")} {sides[side]}{" "}
                    {item.rules.risk
                      ? "자동 주문, 당일 추가 보호매도, 60초 이상 미체결된 전략 지정가 잔량 취소와 토스 시장가 손절 조건 등록·수정·취소에 동의합니다."
                      : "자동 주문에 동의합니다."}
                  </label>
                  <input
                    name="password"
                    type="password"
                    autoComplete="current-password"
                    required
                    placeholder="QuantFlow 비밀번호"
                  />
                </div>
                <button className="badge">실계좌 자동 실행 켜기</button>
              </form>
            )}
          </>
        ))}
    </>
  );
}
export function StrategyDesk({
  manage,
  choices,
  index,
  suffix,
  csrf,
  legacy,
  monitor,
  go,
}: Props) {
  const [tab, open] = useState(0);
  const [data, set] = useState<Data>();
  const [id, choose] = useState<number>();
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const visible = data?.strategies.filter(
    (x) => manage || tab === 0 || x.rules.interval !== "5m",
  );
  const item =
    visible?.find((x) => x.id === id) ?? (id === 0 ? undefined : visible?.[0]);
  async function request(body?: object) {
    wait(true);
    warn("");
    try {
      const res = await fetch(
        "/api/rulesets",
        body
          ? {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrf,
              },
              body: JSON.stringify({
                id: item?.id,
                revision: item?.revision,
                ...body,
              }),
            }
          : {},
      );
      const result = await res.json();
      if (!res.ok) {
        warn(result.detail || "입력 범위와 전략 조건을 확인하세요.");
        return;
      }
      set(result);
      if (body) window.dispatchEvent(new Event("quantflow-runs"));
      if (body)
        choose(
          "action" in body &&
            ["create", "archive"].includes(String(body.action))
            ? undefined
            : item?.id,
        );
    } catch {
      warn("전략 상태 확인 실패 · 새로고침 후 실행 상태를 확인하세요.");
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    void request();
    const reload = () => void request();
    window.addEventListener("quantflow-stopped", reload);
    return () => window.removeEventListener("quantflow-stopped", reload);
  }, []);
  useEffect(() => {
    if (busy || tab !== 0 || !data?.strategies.some((s) => s.paper?.active))
      return;
    const controller = new AbortController();
    const timer = window.setInterval(async () => {
      try {
        const res = await fetch("/api/rulesets", {
          signal: controller.signal,
          cache: "no-store",
        });
        if (!res.ok) throw Error();
        const next: Data = await res.json();
        if (!controller.signal.aborted) set(next);
      } catch {
        if (!controller.signal.aborted)
          warn("모의 상태를 갱신하지 못했습니다. 새로고침하세요.");
      }
    }, 30000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [busy, tab, data]);
  const combined = !manage && tab === 0;
  const running = data?.strategies.filter((x) => x.paper?.active);
  const plans = monitor.state?.plans.filter((p) => p.status === "RUNNING");
  function jump(id: string) {
    document.getElementById(id)?.scrollIntoView({ block: "start" });
  }
  const count = data?.strategies.filter((x) => x.run?.active).length || 0;
  return (
    <>
      {!manage &&
        tab === 2 &&
        data?.unknown?.map((o) => (
          <form
            key={o.id}
            className="scorecard"
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget;
              const fields = new FormData(form);
              form.reset();
              void request({
                action: "reconcile",
                order: o.id,
                confirmed: true,
                reference: fields.get("reference"),
                password: fields.get("password"),
              });
            }}
          >
            <strong>
              미확인 · {o.symbol} {o.side} {o.quantity}주 · {o.price}
            </strong>
            <p>
              {new Date(o.created).toLocaleString()} · 토스 거래 내역과 대조한
              주문만 연결합니다.
            </p>
            <input name="reference" placeholder="토스 주문번호" required />
            <input
              name="password"
              type="password"
              required
              placeholder="QuantFlow 비밀번호"
            />
            <button>확인한 주문 연결</button>
          </form>
        ))}
      <div
        className="flex flex-wrap gap-4 mb-4"
        role="group"
        aria-label="전략 기능"
      >
        {(manage
          ? ["조합 전략", "기본 전략 관리"]
          : ["모의 테스트", "백테스트", "실제 거래"]
        ).map((name, i) => (
          <button
            key={name}
            aria-pressed={tab === i}
            className={(tab === i ? "badge" : "muted") + " font-bold"}
            onClick={() => open(i)}
          >
            {name}
          </button>
        ))}
      </div>
      {manage && tab === 1 ? (
        legacy
      ) : (
        <>
          {combined && (
            <div className="grid sm:grid-cols-2 gap-3 mb-5">
              <section aria-label="커스텀 전략 현황" className="min-w-0">
                <div className="row flex-wrap">
                  <h2>커스텀 전략</h2>
                  <button
                    className="accent"
                    onClick={() => jump("custom-paper")}
                  >
                    설정 보기 ↓
                  </button>
                </div>
                <p>
                  토스 시세 ·{" "}
                  {error
                    ? "갱신 지연"
                    : running
                      ? "진행 중 " + running.length + "개"
                      : "조회 중"}
                </p>
                <div className="scroll">
                  {running?.map((x) => (
                    <button
                      key={x.id}
                      className="stock break-all"
                      onClick={() => {
                        choose(x.id);
                        jump("custom-paper");
                      }}
                    >
                      {x.name}
                      <PaperScore paper={x.paper!} compact />
                    </button>
                  ))}
                  {running?.length === 0 && (
                    <small>조건에 따라 가상 자금으로 매매합니다.</small>
                  )}
                </div>
              </section>
              <section aria-label="분할 전략 현황" className="min-w-0">
                <div className="row flex-wrap">
                  <h2>분할 전략</h2>
                  <button
                    className="accent"
                    onClick={() => jump("split-paper")}
                  >
                    설정 보기 ↓
                  </button>
                </div>
                <p>
                  고정 샘플 가격 ·{" "}
                  {monitor.failed
                    ? "갱신 지연"
                    : plans
                      ? "진행 중 " + plans.length + "개"
                      : "조회 중"}
                </p>
                <div className="scroll">
                  {plans?.map((p) => (
                    <div key={p.id} className="py-2">
                      <b>
                        {monitor.state?.market.find((s) => s.code === p.code)
                          ?.name || p.code}{" "}
                        · {p.side === "BUY" ? "매수" : "매도"}
                      </b>
                      <div className="accent">
                        {p.completed}/{p.rounds}회 · {p.interval}분마다{" "}
                        {p.quantity}주
                      </div>
                    </div>
                  ))}
                  {plans?.length === 0 && (
                    <small>정해진 간격과 수량으로 나눠 매매합니다.</small>
                  )}
                </div>
              </section>
            </div>
          )}
          <div className="row mb-3 flex-wrap scroll-mt-24" id="custom-paper">
            {combined ? (
              <h2>커스텀 전략 실행</h2>
            ) : (
              <b>
                {error
                  ? "실행 상태 재확인 필요"
                  : data
                    ? "실계좌 자동 실행 " + count + "개"
                    : "실행 상태 확인 중"}
              </b>
            )}
            <button disabled={busy} onClick={() => request()}>
              상태 새로고침
            </button>
            {!combined && (count > 0 || error) && (
              <button
                disabled={busy}
                onClick={() =>
                  confirm(
                    "기존 조건주문은 남습니다. 새 보호매도까지 중지할까요?",
                  ) && request({ action: "stopAll" })
                }
              >
                실계좌 전체 자동 실행 중지
              </button>
            )}
          </div>
          {error && <p role="alert">{error}</p>}
          {busy && <p role="status">전략 처리 중…</p>}
          {data && (
            <fieldset
              disabled={busy}
              className="grid gap-3 lg:grid-cols-[15rem_minmax(0,1fr)] items-start"
            >
              <section>
                <h2>전략 목록</h2>
                {visible?.map((x) => (
                  <button
                    key={x.id}
                    className={"stock " + (item?.id === x.id ? "selected" : "")}
                    onClick={() => choose(x.id)}
                  >
                    <b className="break-all">{x.name}</b>
                    {tab === 2 ? (
                      <small className="block">
                        {x.run ? (
                          <>
                            {x.run.active ? "자동 실행 중" : "실행 종료"} · ••••{" "}
                            {x.run.limits.suffix} · {x.run.symbols.length}종목
                          </>
                        ) : (
                          "실계좌 실행 내역 없음"
                        )}
                      </small>
                    ) : (
                      <>
                        {tab === 0 ? (
                          x.paper ? (
                            <PaperScore paper={x.paper} compact />
                          ) : (
                            <small className="block">모의 테스트 전</small>
                          )
                        ) : (
                          <Score item={x} compact />
                        )}
                        <small>
                          {tab === 0
                            ? x.paper?.active
                              ? "모의 진행 중"
                              : x.paper
                                ? "모의 종료"
                                : "미시작"
                            : x.targets.length + "종목"}{" "}
                          · {x.run?.active ? "실행 중" : "자동 실행 꺼짐"}
                        </small>
                      </>
                    )}
                  </button>
                ))}
                <button
                  className="accent mt-3"
                  onClick={() => (manage ? choose(0) : go(3))}
                >
                  {manage ? "+ 새 전략" : "전략 관리 열기"}
                </button>
              </section>
              <section
                key={[tab, item?.id, item?.revision, index, suffix].join(":")}
              >
                {manage ? (
                  <>
                    {item?.cumulative && (
                      <div className="scorecard">
                        <strong>전략 누적 실현손익</strong>
                        {item.cumulative.pending ? (
                          <p>체결 대사 대기</p>
                        ) : Object.keys(item.cumulative.gains ?? {}).length ===
                          0 ? (
                          <p>확정 내역 없음</p>
                        ) : (
                          Object.entries(item.cumulative.gains ?? {}).map(
                            ([c, v]) => {
                              const m = item.cumulative?.metrics?.[c];
                              return (
                                <div key={c}>
                                  <b>
                                    {Number(v).toLocaleString()} {c}
                                  </b>
                                  {m && (
                                    <p>
                                      매도 원가 대비 {m.realizedReturn}% · 체결
                                      주문 {m.trades}건 · 누적 실현손익 최대
                                      하락액{" "}
                                      {Number(m.maxLoss).toLocaleString()} {c}
                                    </p>
                                  )}
                                </div>
                              );
                            },
                          )
                        )}
                      </div>
                    )}
                    {item && (
                      <div className="row mb-3">
                        <button
                          onClick={() =>
                            request({
                              action: "create",
                              name: item.name.slice(0, 55) + " 복사",
                              rules: item.rules,
                            })
                          }
                        >
                          전략 복제
                        </button>
                        <button
                          disabled={item.run?.active}
                          onClick={() =>
                            confirm(item.name + " 전략을 삭제할까요?") &&
                            request({ action: "archive" })
                          }
                        >
                          삭제
                        </button>
                        <button onClick={() => go(2)}>자동매매 열기</button>
                      </div>
                    )}
                    {item?.paper && <PaperScore paper={item.paper} />}
                    {item && item.rules.interval !== "5m" && (
                      <Score item={item} />
                    )}
                    {(item?.run?.active || item?.paper?.active) && (
                      <p>실행 중에는 복제만 가능합니다.</p>
                    )}
                    <fieldset
                      disabled={item?.run?.active || item?.paper?.active}
                    >
                      <Editor item={item} save={request} />
                    </fieldset>
                  </>
                ) : item ? (
                  <Assignment
                    item={item}
                    forward={tab === 0}
                    live={tab === 2}
                    available={data.liveAvailable}
                    choices={choices}
                    index={index}
                    suffix={suffix}
                    save={request}
                  />
                ) : (
                  <p>
                    전략 관리에서 시장 가속도 예시를 저장하거나 직접 조건을
                    조합하세요.
                  </p>
                )}
              </section>
            </fieldset>
          )}
          {combined && (
            <div
              id="split-paper"
              className="scroll-mt-24 mt-6 border-t border-[var(--line)] pt-5"
            >
              <h2>분할 전략 실행</h2>
              <Automation monitor={monitor} csrf={csrf} manage />
            </div>
          )}
        </>
      )}
    </>
  );
}
