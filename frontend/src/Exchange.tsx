import { useEffect, useRef, useState } from "react";
import { ArrowLeftRight, X } from "lucide-react";

type Currency = "KRW" | "USD";
type Quote = { rate: string; validFrom: string; validUntil: string };
const units = { KRW: "원", USD: "달러" };
function display(n: number, c: Currency) {
  return (
    n.toLocaleString("ko-KR", {
      minimumFractionDigits: c === "USD" ? 2 : 0,
      maximumFractionDigits: c === "USD" ? 2 : 0,
    }) + units[c]
  );
}

export function Exchange({
  initial,
  cash,
  suffix,
  close,
}: {
  initial: Currency;
  cash: Record<string, string | null>;
  suffix: string;
  close: () => void;
}) {
  const modal = useRef<HTMLDialogElement>(null);
  const [source, setSource] = useState(initial);
  const target = source === "KRW" ? "USD" : "KRW";
  const [input, edit] = useState("");
  const [quote, setQuote] = useState<Quote>();
  const [failed, fail] = useState(false);
  const [retry, refresh] = useState(0);
  const [message, notify] = useState("");
  const amount = Number(input);
  const balance = cash[source] == null ? NaN : Number(cash[source]);
  const valid =
    (source === "KRW" ? /^\d{1,15}$/ : /^\d{1,12}(\.\d{1,2})?$/).test(input) &&
    amount > 0;
  const rate = Number(quote?.rate);
  function update(text: string) {
    edit(text);
    notify("");
  }
  useEffect(() => {
    modal.current?.showModal();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    async function read() {
      fail(false);
      setQuote(undefined);
      try {
        const res = await fetch("/api/toss/exchange-rate?from=" + source, {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!res.ok) throw Error();
        const data: Quote = await res.json();
        const delay = Date.parse(data.validUntil) - Date.now();
        if (
          !(delay > 0) ||
          !Number.isFinite(Date.parse(data.validFrom)) ||
          !Number.isFinite(+data.rate) ||
          +data.rate <= 0
        )
          throw Error();
        if (controller.signal.aborted) return;
        setQuote(data);
        timer = window.setTimeout(read, Math.min(delay, 60000));
      } catch {
        if (!controller.signal.aborted) fail(true);
      }
    }
    void read();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [source, retry]);
  return (
    <dialog
      ref={modal}
      className="fx"
      aria-labelledby="fx-title"
      onClose={close}
    >
      <div className="row">
        <h2 id="fx-title">환전 계산기</h2>
        <button aria-label="닫기" onClick={() => modal.current?.close()}>
          <X size={20} />
        </button>
      </div>
      <div className="row my-3">
        <b>
          {source} → {target}
        </b>
        <button
          className="accent flex gap-2 items-center"
          onClick={() => {
            setQuote(undefined);
            setSource(target);
            update("");
          }}
        >
          <ArrowLeftRight size={16} />
          방향 전환
        </button>
      </div>
      <label>
        보낼 금액 ({units[source]})
        <input
          inputMode={source === "KRW" ? "numeric" : "decimal"}
          placeholder="0"
          value={input}
          onChange={(e) => update(e.target.value.replace(/,/g, ""))}
        />
      </label>
      <p>
        •••• {suffix} · 매수 가능액{" "}
        {Number.isFinite(balance) ? display(balance, source) : "조회 불가"}
      </p>
      <div className="flex gap-3 my-3">
        {[25, 50, 100].map((n) => (
          <button
            className="badge"
            key={n}
            disabled={!(balance > 0)}
            onClick={() => {
              const factor = source === "USD" ? 100 : 1;
              update(
                String(
                  Math.floor((Math.round(balance * factor) * n) / 100) / factor,
                ),
              );
            }}
          >
            {n}%
          </button>
        ))}
      </div>
      {input && !valid && (
        <p role="alert">
          {source === "KRW"
            ? "1원 이상 정수로 입력하세요."
            : "0.01달러 이상 소수점 두 자리까지 입력하세요."}
        </p>
      )}
      {valid && amount > balance && (
        <p role="alert">현재 매수 가능액을 초과했습니다.</p>
      )}
      <div className="scorecard" aria-live="polite">
        <small>예상 수령액</small>
        <strong className="block text-2xl accent">
          {quote && valid ? display(amount / rate, target) : "—"}
        </strong>
        {quote ? (
          <small>
            1달러 ≈{" "}
            {(source === "KRW" ? rate : 1 / rate).toLocaleString("ko-KR", {
              maximumFractionDigits: 2,
            })}
            원 · {new Date(quote.validFrom).toLocaleTimeString("ko-KR")} 기준
          </small>
        ) : failed ? (
          <button onClick={() => refresh((x) => x + 1)}>
            환율 조회 실패 · 다시 시도
          </button>
        ) : (
          "환율 조회 중…"
        )}
      </div>
      <p>
        토스 참고 환율로 계산한 예상액입니다. 실제 환전 가능액과 적용 환율은
        토스 앱의 증권 → 내 계좌보기에서 확인하고 환전하세요.
      </p>
      <div className="row mt-4 flex-wrap">
        <button
          className="badge"
          disabled={!valid}
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(String(amount));
              notify("보낼 금액을 복사했습니다.");
            } catch {
              notify("입력한 금액을 직접 복사하세요.");
            }
          }}
        >
          보낼 금액 복사
        </button>
        <a
          className="accent"
          href="https://www.tossinvest.com/"
          target="_blank"
          rel="noopener noreferrer"
        >
          토스증권 열기 ↗
        </a>
      </div>
      <small role="status">{message}</small>
    </dialog>
  );
}
