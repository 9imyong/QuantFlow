import { test, expect } from "@playwright/test";

test("토스 기본 화면과 모의투자 분리", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  let mockCalls = 0;
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    const timestamp = "2026-12-28T09:00:00+09:00";
    if (url.pathname === "/api/state") {
      mockCalls++;
      return route.fulfill({ status: 403 });
    }
    const data: Record<string, unknown> = {
      "/api/rulesets": { strategies: [], liveAvailable: false },
      "/api/mock/plans": {
        plans: [],
        logs: [],
        available: 10000000,
        halted: false,
        market: [{ name: "삼성전자", code: "005930", price: 73800 }],
      },
      "/api/session": { user: "owner", toss: true, csrf: "fake" },
      "/api/toss/stock":
        url.searchParams.get("symbol") === "AAPL"
          ? { name: "애플", market: "NASDAQ" }
          : { name: "삼성전자", market: "KOSPI" },
      "/api/toss/ranking": {
        rankedAt: timestamp,
        rankings: [
          {
            rank: 1,
            symbol: "AAPL",
            name: "애플",
            currency: "USD",
            price: { lastPrice: "100", changeRate: "0.052" },
            tradingAmount: "10000",
            tradingVolume: "100",
          },
        ],
      },
      "/api/toss/search": {
        items: [{ name: "삼성전자", symbol: "005930", market: "KOSPI" }],
        missing: [],
      },
      "/api/toss/book": {
        currency: "USD",
        asks: [{ price: "101", volume: "30" }],
        bids: [],
      },
      "/api/toss/trades": [],
      "/api/toss/history": [
        {
          transactionType: "BUY",
          transactionTime: timestamp,
          settled: true,
          symbol: "AAPL",
          currency: "USD",
          quantity: "1",
          filledPrice: "100",
        },
      ],
      "/api/toss/exchange-rate": {
        rate: url.searchParams.get("from") === "KRW" ? "1500" : "0.0007",
        validFrom: new Date().toISOString(),
        validUntil: new Date(Date.now() + 60000).toISOString(),
      },
      "/api/toss/portfolio": {
        accounts: 1,
        suffix: "1234",
        cash: { KRW: "9000", USD: "2" },
        value: { krw: "0", usd: "100" },
        profit: { krw: "0", usd: "10" },
        items: [
          {
            name: "애플",
            symbol: "AAPL",
            currency: "USD",
            quantity: "1",
            price: "100",
            average: "90",
            value: "100",
            profit: "10",
            rate: "0.1111",
          },
        ],
      },
      "/api/toss/quote": { timestamp, lastPrice: "100", currency: "USD" },
      "/api/toss/chart": [
        {
          timestamp,
          openPrice: "98",
          highPrice: "101",
          lowPrice: "97",
          closePrice: "100",
          volume: "30",
        },
      ],
    };
    return route.fulfill({ json: data[url.pathname] });
  });
  await page.routeWebSocket("**/ws/**", (ws) => {
    ws.send(JSON.stringify({ ready: true }));
    ws.send(
      JSON.stringify({ timestamp: "2026-12-28T09:01:00+09:00", price: "110" }),
    );
  });
  await page.goto("/");
  await expect(page.getByText("토스증권 · 조회 전용")).toBeVisible();
  const menu = page.getByRole("navigation", { name: "토스증권 메뉴" });
  await menu.getByText("뉴스 및 공시").click();
  const news = page.getByRole("region", { name: "관심 종목 뉴스 및 공시" });
  await expect(news.getByRole("link")).toHaveCount(0);
  await menu.getByText("포트폴리오").click();
  await expect(page.getByText("100.0%")).toBeVisible();
  await page.getByRole("button", { name: /KRW 현금 매수 가능액/ }).click();
  const fx = page.getByRole("dialog");
  await fx.getByText("50%", { exact: true }).click();
  await expect(fx.getByText("3.00달러", { exact: true })).toBeVisible();
  await fx.getByText("방향 전환").click();
  await fx.getByText("100%", { exact: true }).click();
  await expect(fx.getByText("2,857원", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(fx).toHaveCount(0);
  await page.route(
    "**/api/toss/exchange-rate?from=USD",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await page.getByRole("button", { name: /USD 현금 매수 가능액/ }).click();
  await fx.getByText("환율 조회 실패 · 다시 시도").click();
  await fx.getByText("100%", { exact: true }).click();
  await expect(fx.getByText("2,857원", { exact: true })).toBeVisible();
  await fx.getByRole("button", { name: "닫기" }).click();
  await page.getByRole("table").getByRole("button", { name: /애플/ }).click();
  await expect(
    page.getByLabel("AAPL 1분봉과 거래량").locator("canvas").first(),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: /AAPL .*110[.]00/ }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: /애플.*AAPL.*NASDAQ/ }),
  ).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(menu.getByText("종목 검색")).toHaveCount(0);
  const ranks = page.getByRole("region", { name: "시장 순위" });
  await expect(ranks.getByText("보유", { exact: true })).toBeVisible();
  await ranks.getByText("상승률", { exact: true }).click();
  await expect(ranks.getByText("+5.20%")).toBeVisible();
  await expect(
    page.getByRole("region", { name: "내 보유 종목" }),
  ).toBeVisible();
  await page.getByLabel("종목명 또는 코드").fill("삼성");
  await page.getByRole("button", { name: "검색", exact: true }).click();
  await page.getByRole("button", { name: /삼성전자.*KOSPI/ }).click();
  await expect(
    page.getByRole("heading", { name: /삼성전자.*005930/ }),
  ).toBeVisible();
  await expect(
    page.getByText("최근 시장 체결", { exact: false }),
  ).toBeVisible();
  await expect(page.getByText("검색 결과", { exact: false })).toHaveCount(0);
  await ranks.getByRole("button", { name: /애플/ }).click();
  await expect(page.getByRole("heading", { name: /애플.*AAPL/ })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.getByText("☆ 관심 추가").click();
  await menu.getByText("뉴스 및 공시").click();
  await expect(news.getByText("애플")).toBeVisible();
  await expect(news.getByText("삼성전자")).toHaveCount(0);
  await expect(news.getByRole("link", { name: /SEC/ })).toHaveAttribute(
    "href",
    /CIK=AAPL/,
  );
  await menu.getByText("거래 내역").click();
  await expect(page.getByRole("cell", { name: "결제 완료" })).toBeVisible();
  expect(mockCalls).toBe(0);
  await expect(page.getByText("모의투자 열기")).toHaveCount(0);
  const result = {
    at: Date.now() / 1000,
    gain: 8,
    drawdown: 3,
    trades: 4,
    curve: [0, -1, 8],
    eligible: true,
    long: true,
  };
  let strategy: any;
  await page.route("**/api/rulesets", (route) => {
    if (route.request().method() === "POST") {
      const body = route.request().postDataJSON();
      if (body.action === "create")
        strategy = { ...body, id: 1, revision: 1, targets: [], tests: {} };
      else if (body.action === "test") {
        const pos = { gain: 0, drawdown: 0, trades: 0, note: "첫 시세 대기" };
        strategy.paper = {
          started: Date.now() / 1000,
          active: true,
          targets: [
            { symbol: "AAPL", name: "애플" },
            { symbol: "005930", name: "삼성전자" },
          ],
          positions: { AAPL: pos, "005930": pos },
        };
        strategy.revision++;
      } else if (body.action === "backtest") {
        expect(body.symbols.sort()).toEqual(["005930", "AAPL"]);
        strategy.targets = [
          { symbol: "AAPL", name: "애플", currency: "USD" },
          { symbol: "005930", name: "삼성전자", currency: "KRW" },
        ];
        strategy.tests = {
          AAPL: result,
          "005930": { ...result, eligible: false },
        };
        strategy.revision++;
      } else throw Error("Unexpected action");
    }
    return route.fulfill({
      json: { strategies: strategy ? [strategy] : [], liveAvailable: true },
    });
  });
  await menu.getByText("전략 관리").click();
  await page.getByLabel("전략별 위험 관리").check();
  await expect(page.getByLabel("익절 매도 비율 (%)")).toHaveValue("50");
  await page.getByLabel("재매수 대기 (분)").fill("30");
  await page.getByLabel("전략별 위험 관리").uncheck();
  await page.getByText("전략 저장").click();
  await expect(page.getByText("전략 복제")).toBeVisible();
  await menu.getByText("자동매매").click();
  await page.getByRole("button", { name: /＋ 애플/ }).click();
  await page.getByPlaceholder("종목명 또는 티커 검색").fill("삼성");
  await page.getByRole("button", { name: "검색", exact: true }).click();
  await page.getByRole("button", { name: /＋ 삼성전자/ }).click();
  await page.getByText("모의 테스트 시작").click();
  await expect(page.getByText("0.00%", { exact: true })).toBeVisible();
  await expect(page.getByText("모의 테스트 종료")).toBeVisible();
  await expect(
    page.getByRole("region", { name: "커스텀 전략 현황" }),
  ).toContainText("진행 중 1개");
  await expect(
    page.getByRole("region", { name: "분할 전략 현황" }),
  ).toContainText("진행 중 0개");
  await expect(page.getByText("분할 전략 시작")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "백테스트", exact: true }).click();
  await page.getByText("백테스트 실행").click();
  await expect(page.getByText(/미통과 · 최대 낙폭/)).toBeVisible();
  await expect(page.getByText("+80,000원", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "모의 테스트", exact: true }).click();
  await expect(page.getByText("0.00%", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "실제 거래" }).click();
  await expect(
    page.getByText("실계좌 자동 실행 내역이 없습니다."),
  ).toBeVisible();
  await expect(
    page.getByText(
      /백테스트 손익|최대 낙폭|마지막 신호|80,000원|40,000원|8.00%|0.00%/,
    ),
  ).toHaveCount(0);
  await expect(page.getByText("실계좌 자동 실행 켜기")).toHaveCount(0);
  await expect(
    page.getByText("표본 외 검증과 안전 심사를 마친 종목이 없습니다."),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /＋ 애플/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "긴급 정지" })).toBeVisible();
  await expect(page.getByRole("button", { name: /＋ 삼성전자/ })).toHaveCount(
    0,
  );
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  let trial: any;
  await page.route("**/api/strategies", (route) => {
    if (route.request().method() === "GET")
      return route.fulfill({
        json: {
          recent: trial ? [trial] : [],
          selected: trial?.adopted ? [trial] : [],
        },
      });
    const body = route.request().postDataJSON();
    if (body.id) trial.adopted = body.adopted;
    else
      trial = {
        id: 1,
        name: "애플",
        symbol: "AAPL",
        config: body,
        adopted: "",
        results: {
          start: "2026-01-01",
          end: "2026-05-01",
          benchmark: 5,
          rules: {
            trend: result,
            breakout: { ...result, gain: 2, eligible: false },
            reversion: { ...result, gain: -2, eligible: false },
          },
        },
      };
    return route.fulfill({ json: trial });
  });
  await menu.getByText("자동매매").click();
  await page.getByRole("button", { name: "모의 테스트", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "분할 전략 시작" }),
  ).toBeEnabled();
  await expect(
    page.getByRole("group", { name: "전략 기능" }).getByRole("button"),
  ).toHaveText(["모의 테스트", "백테스트", "실제 거래"]);
  await expect(page.getByText("등록한 전략이 없습니다.")).toBeVisible();
  await menu.getByText("전략 관리").click();
  await page.getByRole("button", { name: "기본 전략 관리" }).click();
  await page.getByText("모의 테스트로 전략 추가").click();
  await page.getByText("모의 테스트 실행").click();
  await expect(
    page.getByRole("button", { name: "전략 채택", disabled: true }),
  ).toHaveCount(2);
  page.once("dialog", (d) => d.accept());
  await page
    .getByRole("button", { name: "전략 채택", disabled: false })
    .click();
  await expect(page.getByText("채택 중")).toBeVisible();
  await menu.getByText("전략 관리").click();
  await page.getByRole("button", { name: "기본 전략 관리" }).click();
  await expect(page.getByText("다시 테스트")).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await page.getByText("채택 해제").click();
  await expect(page.getByText("채택 해제")).toHaveCount(0);
  expect(mockCalls).toBe(0);
  expect(errors).toEqual([]);
});
