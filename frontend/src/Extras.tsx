import { useState } from "react";
import type { usePlans } from "./Automation";
import { simulate } from "./simulate";

export function Backtest({
  bars,
  name,
}: {
  bars: { open: number; close: number }[];
  name: string;
}) {
  const [period, set] = useState(10);
  if (bars.length <= period)
    return (
      <section>
        <p>계산에 필요한 분봉이 부족합니다.</p>
        <button onClick={() => set(5)}>5봉으로 변경</button>
      </section>
    );
  const result = simulate(bars, period);
  const percent = (v: number) => (v * 100).toFixed(2) + "%";
  const min = Math.min(...result.values, 1),
    max = Math.max(...result.values, 1);
  const y = (v: number) => 145 - (135 * (v - min)) / (max - min || 1);
  return (
    <section>
      <h2>{name} · 이동평균 백테스트</h2>
      <p>
        최근 1분봉 {bars.length}개 · 종가가 이동평균을 넘으면 다음 봉 시가에
        전액 매수, 이하이면 다음 봉 시가에 전량 매도합니다.
      </p>
      <label>
        이동평균 기간
        <select value={period} onChange={(e) => set(+e.target.value)}>
          {[5, 10, 20, 40].map((n) => (
            <option key={n} value={n}>
              {n}봉
            </option>
          ))}
        </select>
      </label>
      <div className="stats">
        <div>
          <small>전략 수익률</small>
          <br />
          <strong className="accent">
            {percent(result.values.at(-1)! - 1)}
          </strong>
        </div>
        <div>
          <small>단순 보유 수익률</small>
          <br />
          <strong>{percent(bars.at(-1)!.close / bars[period].open - 1)}</strong>
        </div>
        <div>
          <small>최대 낙폭</small>
          <br />
          <strong>{percent(result.drawdown)}</strong>
        </div>
        <div>
          <small>매매 횟수</small>
          <br />
          <strong>{result.trades}회</strong>
        </div>
      </div>
      <svg
        role="img"
        aria-label="전략 평가액 추이"
        viewBox="0 0 600 160"
        className="w-full"
      >
        <line
          x1="0"
          x2="600"
          y1={y(1)}
          y2={y(1)}
          stroke="var(--muted)"
          strokeDasharray="3 4"
        />
        <polyline
          fill="none"
          stroke="var(--green)"
          strokeWidth="2"
          points={result.values
            .map((v, i) =>
              [(600 * i) / (result.values.length - 1), y(v)].join(","),
            )
            .join(" ")}
        />
      </svg>
      <p>
        점선은 시작 자산입니다. 소수점 수량을 가정하며 거래 비용·세금·슬리피지는
        제외합니다. 실제 주문은 발생하지 않습니다.
      </p>
    </section>
  );
}

export function Extras({
  page,
  monitor,
  favorites = [],
}: {
  page: number;
  monitor: ReturnType<typeof usePlans>;
  favorites?: { symbol: string; name: string }[];
}) {
  if (page === 9)
    return (
      <section aria-label="관심 종목 뉴스 및 공시">
        <h2>
          관심 종목 뉴스 및 공시{" "}
          <span className="accent">{favorites.length}</span>
        </h2>
        {!favorites.length ? (
          <p>실시간 차트에서 ☆ 관심 추가를 누르면 이곳에 표시됩니다.</p>
        ) : (
          <p>관심 종목별로 외부 뉴스와 공시 검색 결과를 새 탭에서 엽니다.</p>
        )}
        {favorites.map(({ symbol, name }) => {
          const domestic = /^[0-9][A-Z0-9]{5}$/.test(symbol);
          const code = encodeURIComponent(symbol);
          const filing = domestic
            ? "https://dart.fss.or.kr/dsab001/main.do?autoSearch=true&textCrpNm=" +
              code
            : "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=" +
              code;
          return (
            <div
              className="row flex-wrap border-t border-current/10 py-4"
              key={symbol}
            >
              <div>
                <strong>{name || symbol}</strong>
                <small className="block">{symbol}</small>
              </div>
              <div className="flex gap-3 flex-wrap">
                <a
                  className="badge"
                  target="_blank"
                  rel="noreferrer"
                  href={
                    "https://search.naver.com/search.naver?where=news&query=" +
                    encodeURIComponent((name || symbol) + " 주식")
                  }
                >
                  뉴스 ↗
                </a>
                <a
                  className="badge"
                  target="_blank"
                  rel="noreferrer"
                  href={filing}
                >
                  {domestic ? "DART 공시" : "SEC 공시"} ↗
                </a>
              </div>
            </div>
          );
        })}
      </section>
    );
  if (page === 11)
    return (
      <section>
        <h2>모의 자동매매 알림</h2>
        {monitor.failed && <p>상태 갱신 지연</p>}
        {monitor.state?.halted && (
          <p className="warning">모의 계좌 긴급 중지</p>
        )}
        {!monitor.state?.logs?.length && (
          <p>아직 실행된 전략 주문이 없습니다.</p>
        )}
        {monitor.state?.logs?.map((r, i) => (
          <div className="row mb-3 flex-wrap" key={i}>
            <small>{new Date(r.created).toLocaleString("ko-KR")}</small>
            <span>
              {monitor.state?.market.find((m) => m.code === r.code)?.name}{" "}
              {r.quantity}주 {r.side === "BUY" ? "매수" : "매도"}
            </span>
            <b>{r.status === "FILLED" ? "체결" : r.reason || r.status}</b>
          </div>
        ))}
      </section>
    );
  return (
    <section>
      <h2>화면 설정</h2>
      <label>
        테마
        <select
          defaultValue={localStorage.theme || "dark"}
          onChange={(e) => {
            localStorage.theme = e.target.value;
            location.reload();
          }}
        >
          <option value="dark">다크</option>
          <option value="light">라이트</option>
        </select>
      </label>
      <label>
        글자 크기
        <select
          defaultValue={localStorage.qfSize || "100%"}
          onChange={(e) => {
            localStorage.qfSize = e.target.value;
            document.documentElement.style.zoom = e.target.value;
          }}
        >
          {["90%", "100%", "110%", "125%"].map((size) => (
            <option key={size}>{size}</option>
          ))}
        </select>
      </label>
      <p>설정은 이 브라우저에 저장됩니다.</p>
    </section>
  );
}
