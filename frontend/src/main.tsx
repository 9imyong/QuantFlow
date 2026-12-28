import "@fontsource-variable/noto-sans-kr";
import { createRoot } from "react-dom/client";
import { useEffect, useState, useRef, useCallback } from "react";
import {
  Activity,
  Sun,
  Moon,
  LogOut,
  OctagonPause,
  Radio,
  ChartCandlestick,
  LayoutDashboard,
  Wallet,
  History,
  Search,
  Bot,
  SlidersHorizontal,
  FlaskConical,
  Newspaper,
  Brain,
  Bell,
  Settings,
  Layers,
} from "lucide-react";
import { Button } from "./components/ui/button";
import { Terminal } from "./Terminal";
import type { Snapshot } from "./domain";
import "./style.css";

const pages = [
  "대시보드",
  "주식 거래",
  "자동매매",
  "전략 관리",
  "백테스팅",
  "모의투자",
  "포트폴리오",
  "종목 검색",
  "거래 내역",
  "뉴스 및 공시",
  "AI 분석",
  "알림",
  "시스템 설정",
];
const icons = [
  LayoutDashboard,
  ChartCandlestick,
  Bot,
  SlidersHorizontal,
  FlaskConical,
  Layers,
  Wallet,
  Search,
  History,
  Newspaper,
  Brain,
  Bell,
  Settings,
];
type Session = { user: string | null; csrf: string };
async function api<T>(path: string, csrf = "", data?: object): Promise<T> {
  const res = await fetch("/api/" + path, {
    cache: "no-store",
    method: data ? "POST" : "GET",
    headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
    body: JSON.stringify(data),
  });
  if (!res.ok)
    throw Error(
      path === "login"
        ? "로그인 정보를 확인하세요."
        : res.status === 403
          ? "세션이 만료되었습니다. 다시 로그인하세요."
          : res.status === 409
            ? "이미 변경된 주문입니다."
            : "요청 실패 · 계좌 상태를 다시 확인하세요.",
    );
  return res.json();
}
function Logo() {
  return (
    <strong className="flex items-center gap-2 text-xl tracking-tight">
      <Activity className="accent" />
      QuantFlow
    </strong>
  );
}
function App() {
  const [session, setSession] = useState<Session>();
  const [error, fail] = useState("");
  const [light, toggle] = useState(localStorage.theme === "light");
  const [page, go] = useState(0);
  const [data, set] = useState<Snapshot>();
  const [online, connect] = useState(false);
  const [busy, wait] = useState(false);
  const generation = useRef(0);
  const reload = useCallback(async () => {
    const id = ++generation.current;
    try {
      const next = await api<Snapshot>("state");
      if (next.mode !== "MOCK") throw Error("지원하지 않는 환경입니다.");
      if (generation.current === id)
        set((prev) => ({ ...next, market: prev?.market ?? next.market }));
    } catch (e) {
      if (generation.current === id) {
        fail((e as Error).message);
        set(undefined);
      }
    }
  }, []);
  useEffect(() => {
    api<Session>("session")
      .then(setSession)
      .catch(() => fail("서버에 연결할 수 없습니다."));
  }, []);
  useEffect(() => {
    if (!session?.user) return;
    let stop = false,
      timer: number,
      socket: WebSocket;
    function start() {
      socket = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/ws/state",
      );
      socket.onopen = () => {
        connect(true);
        void reload();
      };
      socket.onmessage = () => void reload();
      socket.onclose = () => {
        connect(false);
        if (!stop) timer = window.setTimeout(start, 2500);
      };
    }
    void reload();
    start();
    const poll = setInterval(reload, 30000);
    return () => {
      stop = true;
      clearInterval(poll);
      clearTimeout(timer);
      socket.close();
      generation.current++;
    };
  }, [session, reload]);
  async function send(path: string, body: object) {
    if (busy) return;
    wait(true);
    fail("");
    try {
      if (path === "login" || path === "logout") {
        const next = await api<Session>(path, session?.csrf, body);
        setSession(next);
        set(undefined);
        go(0);
      } else {
        await api(path, session?.csrf, body);
        await reload();
      }
    } catch (e) {
      fail((e as Error).message);
      if (session?.user) await reload();
    } finally {
      wait(false);
    }
  }
  return (
    <div className={light ? "app light" : "app"}>
      {!session?.user ? (
        <main className="login">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void send(
                "login",
                Object.fromEntries(new FormData(e.currentTarget)),
              );
            }}
          >
            <Logo />
            <div className="spark" aria-hidden>
              {[
                14, 26, 20, 36, 29, 35, 52, 43, 60, 50, 49, 64, 76, 62, 57, 71,
                85, 96, 86, 100,
              ].map((v, i) => (
                <i key={i} style={{ height: v + "%" }} />
              ))}
            </div>
            <h1>모의투자 로그인</h1>
            <p>샘플 계좌와 가상 시세를 이용합니다.</p>
            <label>
              사용자 이름
              <input required autoComplete="username" name="username" />
            </label>
            <label>
              비밀번호
              <input
                required
                type="password"
                autoComplete="current-password"
                name="password"
              />
            </label>
            <Button className="w-full" disabled={!session || busy}>
              {session ? "로그인" : "연결 중…"}
            </Button>
            {error && (
              <p role="alert" className="up">
                {error}{" "}
                <button type="button" onClick={() => location.reload()}>
                  다시 연결
                </button>
              </p>
            )}
          </form>
        </main>
      ) : (
        <>
          <header>
            <Logo />
            <b className="badge">MOCK · 샘플</b>
            <span className="muted">자동매매 꺼짐</span>
            <span
              className={
                "ml-auto flex items-center gap-1 " + (online ? "accent" : "up")
              }
            >
              <Radio size={15} />
              {online ? "연결됨" : "재연결 중"}
            </span>
            {data && (
              <Button
                className="stop"
                onClick={() => {
                  if (
                    !data.halted ||
                    confirm("신규 모의 주문을 다시 허용할까요?")
                  )
                    void send("halt", { halted: !data.halted });
                }}
                disabled={busy}
              >
                <OctagonPause />
                {data.halted ? "중지 해제" : "긴급 중지"}
              </Button>
            )}
            <button
              aria-label="테마 전환"
              onClick={() => {
                localStorage.theme = light ? "dark" : "light";
                toggle(!light);
              }}
            >
              {light ? <Moon /> : <Sun />}
            </button>
            <button
              aria-label="로그아웃"
              onClick={() => void send("logout", {})}
            >
              <LogOut />
            </button>
          </header>
          <div className="workspace">
            <nav>
              {pages.map((name, i) => {
                const Icon = icons[i];
                return (
                  <button
                    key={name}
                    aria-current={page === i ? "page" : undefined}
                    onClick={() => go(i)}
                  >
                    <Icon size={17} />
                    {name}
                  </button>
                );
              })}
            </nav>
            <main className="content">
              <div className="flex items-center gap-3 mb-4">
                <h1>{pages[page]}</h1>
                <span className="muted">KRW · {session.user}</span>
              </div>
              {error && (
                <div role="alert" className="warning">
                  {error}{" "}
                  <button onClick={() => location.reload()}>새로고침</button>
                </div>
              )}
              {data?.halted && (
                <p className="warning">
                  신규 주문 중지 · 기존 주문은 직접 취소하세요. 보유 종목은
                  유지됩니다.
                </p>
              )}
              {data ? (
                <Terminal {...{ page, data, go, send, light, busy }} />
              ) : (
                !error && "계좌 불러오는 중…"
              )}
            </main>
          </div>
        </>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
