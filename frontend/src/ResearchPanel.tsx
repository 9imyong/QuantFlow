import { useState, useEffect } from "react";
export type Experiment = {
  id: number;
  status: string;
  symbols: string[];
  version__revision: number;
  policy: {
    model: string;
    market: string;
    hypothesis: string;
    targets?: { symbol: string; name: string; currency?: string }[];
    start: string;
    end: string;
  };
  result: {
    reason?: string;
    holdout?: {
      gain: number;
      drawdown: number;
      excess: number;
      trades: number;
      benchmark: number;
      matched: number;
      curve?: Record<string, [number, number]>;
    };
    dsr?: number;
    pbo?: number;
  };
};
export type Unknown = {
  id: string;
  symbol: string;
  quantity: number;
  price: string;
  side: string;
  created: string;
};
const statuses: Record<string, string> = {
  REGISTERED: "등록 완료",
  RUNNING: "평가 중",
  WAITING: "데이터 대기",
  HOLD: "검증 보류",
  FAILED: "기준 미달",
  PASSED: "안전 심사 대기",
  REVIEWED: "심사 완료",
};
export function ResearchPanel({
  experiments,
  symbols,
  save,
  trend,
}: {
  experiments: Experiment[];
  symbols: string[];
  save: (body: object) => Promise<void>;
  trend: boolean;
}) {
  return (
    <section className="scorecard my-4">
      <h3>표본 외 검증</h3>
      <p>
        위 단기 결과는 참고용입니다. 투자 가설과 비용을 먼저 등록하세요. 최종
        구간은 한 번만 평가합니다.
      </p>
      <details className="my-3">
        <summary className="cursor-pointer">+ 검증 기준 사전 등록</summary>
        <form
          className="mt-3"
          onSubmit={(e) => {
            e.preventDefault();
            const policy = Object.fromEntries(new FormData(e.currentTarget));
            void save({ action: "register", policy, symbols });
          }}
        >
          <p>선택 종목 · {symbols.join(", ") || "종목을 선택하세요"}</p>
          <label>
            검증할 가설
            <input required name="hypothesis" maxLength={300} />
          </label>
          <div className="grid sm:grid-cols-2 gap-2">
            <label>
              시장
              <select
                name="market"
                defaultValue={symbols[0] === "SPY" ? "US" : "KR"}
              >
                <option value="KR">국내 · 원</option>
                <option value="US">미국 · 달러</option>
              </select>
            </label>
            <label>
              연구 모형
              <select name="model" defaultValue={trend ? "trend" : "custom"}>
                {!trend && <option value="custom">현재 조합 전략</option>}
                <option value="trend">지수 ETF · 200일선</option>
                <option value="volatility">ETF · 변동성 조절</option>
                <option value="atr">ETF · ATR 수량 조절</option>
                <option value="regime">시장 국면 · 상승/횡보/하락</option>
                <option value="wilder">Wilder RSI 눌림목</option>
                <option value="momentum">상대 모멘텀 · 연구 전용</option>
              </select>
            </label>
            <label>
              시작일
              <input name="start" type="date" required />
            </label>
            <label>
              종료일
              <input name="end" type="date" required />
            </label>
            {[
              ["capital", "초기 자금"],
              ["minTrades", "구간별 최소 주문 수"],
              ["minExcess", "최소 초과수익 (%p)"],
              ["maxDrawdown", "최대 낙폭 (%)"],
              ["slippage", "편도 슬리피지 (%)"],
              ["tax", "매도 세금 (%)"],
              ["participation", "거래량 상한 (%)"],
            ].map(([key, label], i) => (
              <label key={key}>
                {label}
                <input
                  name={key}
                  type="number"
                  step={i < 2 ? 1 : 0.01}
                  min={i < 2 ? 1 : 0}
                  required
                />
              </label>
            ))}
          </div>
          <button disabled={!symbols.length}>실험 등록</button>
        </form>
      </details>
      {experiments.map((x) => (
        <article key={x.id} className="border-t py-3">
          <strong>
            #{x.id} · {x.policy.market} · {x.symbols.join(", ")} ·{" "}
            {statuses[x.status] || x.status}
          </strong>
          <p>
            {x.policy.hypothesis} · {x.policy.start} ~ {x.policy.end}
          </p>
          {x.result.reason && <p className="warning">{x.result.reason}</p>}
          {x.result.holdout && (
            <>
              {x.result.holdout.curve && (
                <Curve values={x.result.holdout.curve} />
              )}
              <p>
                최종 구간 수익률 {x.result.holdout.gain.toFixed(2)}% · 낙폭{" "}
                {x.result.holdout.drawdown.toFixed(2)}% · 주문{" "}
                {x.result.holdout.trades}회
              </p>
              <p>
                장기 보유 {x.result.holdout.benchmark.toFixed(2)}% · 동일 노출
                대비 {x.result.holdout.excess.toFixed(2)}%p · DSR{" "}
                {x.result.dsr?.toFixed(2) ?? "보류"} · PBO{" "}
                {x.result.pbo?.toFixed(2) ?? "보류"}
              </p>
            </>
          )}
          {["REGISTERED", "WAITING"].includes(x.status) && (
            <button
              onClick={() =>
                void save({ action: "validate", experiment: x.id })
              }
            >
              등록 기준으로 검증
            </button>
          )}
        </article>
      ))}
    </section>
  );
}

export function SafetyBar({ csrf }: { csrf: string }) {
  const [state, set] = useState<{
    active: number;
    protectedCount: number;
    outstanding: number;
    worker: boolean;
    autoEnabled?: boolean;
    unknown: number;
    alerts?: string[];
  }>();
  const [message, show] = useState("");
  async function refresh(stop = false) {
    try {
      const response = await fetch(
        "/api/rulesets?safety=1",
        stop
          ? {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrf,
              },
              body: JSON.stringify({ action: "stopAll" }),
            }
          : { cache: "no-store" },
      );
      if (!response.ok) throw Error();
      set(await response.json());
      if (stop) window.dispatchEvent(new Event("quantflow-stopped"));
      show(
        stop
          ? "새 자동 전송을 중지했습니다. 접수된 일반·조건 주문은 토스에서 확인하세요."
          : "",
      );
    } catch {
      show("실행 상태 확인 실패 · 토스 주문 내역을 확인하세요.");
    }
  }
  useEffect(() => {
    void refresh();
    const reload = () => void refresh();
    window.addEventListener("quantflow-runs", reload);
    const id = setInterval(() => void refresh(), 30000);
    return () => {
      clearInterval(id);
      window.removeEventListener("quantflow-runs", reload);
    };
  }, []);
  return (
    <div className="safety-strip">
      <div>
        <strong>실계좌</strong>{" "}
        {state?.active != null ? (
          <>
            자동 실행 {state.active} · 보호 전용 {state.protectedCount} ·
            조건주문 확인 {state.outstanding} · 미확인 {state.unknown}
            {state.autoEnabled === false
              ? " · 실거래 자동 주문 꺼짐"
              : !state.worker && " · 워커 확인 필요"}
          </>
        ) : (
          "자동 실행 확인 중"
        )}
      </div>
      <button
        type="button"
        onClick={() => {
          if (
            confirm(
              "모든 전략에서 보호매도를 포함한 새 자동 전송을 중지합니다. 이미 접수한 주문은 취소되지 않습니다. 계속할까요?",
            )
          )
            void refresh(true);
        }}
      >
        긴급 정지
      </button>
      {state?.alerts?.map((item) => (
        <p className="warning" role="alert" key={item}>
          {item}
        </p>
      ))}
      {message && <p role="alert">{message}</p>}
    </div>
  );
}

function Curve({ values }: { values: Record<string, [number, number]> }) {
  const months = Object.keys(values).sort();
  const rows = [[100, 100], ...months.map((m) => values[m])];
  const lo = Math.min(...rows.flat()),
    hi = Math.max(...rows.flat());
  return (
    <div>
      <small>
        시작 100 · <b style={{ color: "#219a86" }}>전략</b> /{" "}
        <b style={{ color: "#6589ef" }}>장기 보유</b> · {months[0]} ~{" "}
        {months.at(-1)}
      </small>
      <svg
        viewBox="0 0 400 110"
        width="100%"
        role="img"
        aria-label="월말 자산 비교"
      >
        {["#6589ef", "#219a86"].map((color, j) => (
          <polyline
            key={color}
            fill="none"
            stroke={color}
            strokeWidth="2.5"
            points={rows
              .map((r, i) =>
                [
                  5 + (i * 390) / (rows.length - 1),
                  105 - (100 * (r[1 - j] - lo)) / (hi - lo || 1),
                ].join(","),
              )
              .join(" ")}
          />
        ))}
      </svg>
      <details>
        <summary>월별 수익률 비교</summary>
        {months.map((m, i) => (
          <p key={m}>
            {m} ·{" "}
            {values[m]
              .map((n, j) => ((n / rows[i][j] - 1) * 100).toFixed(2) + "%")
              .join(" / ")}
          </p>
        ))}
      </details>
    </div>
  );
}
