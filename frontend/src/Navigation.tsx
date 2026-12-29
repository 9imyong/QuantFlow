import {
  Star,
  ChartCandlestick,
  LayoutDashboard,
  Wallet,
  History,
  Bot,
  SlidersHorizontal,
  FlaskConical,
  Newspaper,
  Bell,
  Settings,
} from "lucide-react";
const links = [
  [0, "대시보드", LayoutDashboard],
  [1, "주식 거래", ChartCandlestick],
  [2, "자동매매", Bot],
  [3, "전략 관리", SlidersHorizontal],
  [4, "백테스팅", FlaskConical],
  [6, "포트폴리오", Wallet],
  [8, "거래 내역", History],
  [9, "뉴스 및 공시", Newspaper],
  [10, "관심 종목", Star],
  [11, "알림", Bell],
  [12, "시스템 설정", Settings],
] as const;
export const pages = Object.fromEntries(links.map(([id, name]) => [id, name]));

export function Navigation({
  page,
  go,
  live = false,
}: {
  page: number;
  go: (p: number) => void;
  live?: boolean;
}) {
  return (
    <nav aria-label={live ? "토스증권 메뉴" : "모의투자 메뉴"}>
      {links.map(([i, name, Icon]) => {
        return (
          <button
            key={name}
            aria-current={page === i ? "page" : undefined}
            onClick={() => go(i)}
          >
            <Icon size={17} />
            {live && i === 1 ? "실시간 차트" : name}
          </button>
        );
      })}
    </nav>
  );
}
