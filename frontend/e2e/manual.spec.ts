import { test, expect } from "@playwright/test";

test("실계좌 미리보기 후 명시적으로 확인한 주문만 한 번 전송", async ({
  page,
}) => {
  let submitted = 0;
  const preview = {
    id: "sample",
    symbol: "005930",
    name: "삼성전자",
    currency: "KRW",
    quantity: 2,
    side: "BUY",
    price: "70000",
    total: "140000",
    capacity: "200000",
    suffix: "1234",
    expires: new Date(Date.now() + 60000).toISOString(),
  };
  await page.routeWebSocket("**/ws/**", () => {});
  await page.route("**/api/**", (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === "/api/manual-orders/size") {
      const { side, percent, price } = req.postDataJSON();
      const capacity = side === "BUY" ? 200000 : 3.5;
      const quantity = Math.floor(
        (capacity * percent) / 100 / (side === "BUY" ? Number(price) : 1),
      );
      return route.fulfill({
        json: {
          capacity: String(capacity),
          quantity,
          total: String(quantity * Number(price)),
        },
      });
    }
    if (path === "/api/manual-orders") {
      if (req.method() === "GET")
        return route.fulfill({
          json: [{ ...preview, status: "ACCEPTED", detail: "토스 주문 접수" }],
        });
      const body = req.postDataJSON();
      if (body.confirm) {
        expect(body).toEqual({
          confirm: "sample",
          live: true,
          password: "fixture",
        });
        submitted++;
        return route.fulfill({
          json: { ...preview, status: "QUEUED" },
          status: 202,
        });
      }
      expect(body).toEqual({
        symbol: "005930",
        index: 0,
        side: "BUY",
        suffix: "1234",
        quantity: 2,
        price: "70000",
      });
      return route.fulfill({ json: preview });
    }
    const fixtures: Record<string, unknown> = {
      "/api/session": { toss: true, manual: true, user: "owner", csrf: "fake" },
      "/api/mock/plans": { plans: [] },
      "/api/toss/portfolio": {
        accounts: 1,
        suffix: "1234",
        items: [],
        value: {},
        profit: {},
        cash: {},
      },
      "/api/toss/stock": { name: "삼성전자", market: "KOSPI" },
      "/api/toss/chart": [],
      "/api/toss/quote": {
        lastPrice: "70000",
        currency: "KRW",
        timestamp: new Date().toISOString(),
      },
    };
    return route.fulfill({ json: fixtures[path] });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "매도", exact: true }).click();
  await expect(page.getByText("005930 실계좌 매도")).toBeVisible();
  await page.getByRole("button", { name: "전량", exact: true }).click();
  await expect(page.getByLabel("수량 (주)")).toHaveValue("3");
  await page.getByRole("button", { name: "매수", exact: true }).click();
  const qty = page.getByLabel("수량 (주)");
  await page.getByRole("button", { name: "25%", exact: true }).click();
  await expect(page.getByText(/정수 수량이 1주 미만/)).toBeVisible();
  await page.getByLabel("직접 입력 비율").fill("55");
  await page.getByRole("button", { name: "수량 계산" }).click();
  await expect(qty).toHaveValue("1");
  await page.getByLabel("지정가 (KRW)").fill("71000");
  await expect(qty).toHaveValue("");
  await page.getByLabel("지정가 (KRW)").fill("70000");
  await page.getByRole("button", { name: "전액", exact: true }).click();
  await expect(qty).toHaveValue("2");
  expect(submitted).toBe(0);
  await page.getByRole("button", { name: "주문 미리보기" }).click();
  await expect(page.getByText(/140,000/)).toBeVisible();
  await page.getByLabel("QuantFlow 로그인 비밀번호").fill("fixture");
  await page.getByText("실제 매수 전송").click();
  expect(submitted).toBe(0);
  await page.getByRole("checkbox").check();
  await page.getByText("실제 매수 전송").click();
  await expect(page.getByText(/접수 완료/)).toBeVisible();
  expect(submitted).toBe(1);
});
