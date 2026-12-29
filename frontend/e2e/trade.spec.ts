import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";

test("샘플 계좌 주문, 다른 탭 갱신, 새로고침 및 취소", async ({
  page,
  context,
}) => {
  const username = "e2e-" + randomUUID();
  const password = randomUUID();
  const manage = (script: string) =>
    execFileSync(
      "docker",
      ["compose", "exec", "-T", "api", "python", "src/manage.py", "shell"],
      { input: script },
    );
  manage(
    `from django.contrib.auth.models import User; User.objects.create_user("${username}",password="${password}")\n`,
  );
  try {
    await page.goto("/");
    await page.getByLabel("사용자 이름").fill(username);
    await page.getByLabel("비밀번호").fill(password);
    await page.getByRole("button", { name: "로그인", exact: true }).click();
    await expect(page.getByText("연결됨")).toBeVisible();
    await expect(page.getByText("13,629,000", { exact: false })).toBeVisible();
    const other = await context.newPage();
    await other.goto("/");
    await expect(other.getByText("연결됨")).toBeVisible();
    await page.getByText("거래하기").click();
    await expect(page.locator("canvas").first()).toBeVisible();
    const fonts = await page.evaluate(
      async () =>
        (await document.fonts.load('14px "Noto Sans KR Variable"', "주식 거래"))
          .length,
    );
    expect(fonts).toBeGreaterThan(0);
    await page.screenshot({ path: test.info().outputPath("terminal.png") });
    await page.getByLabel("수량 (주)").fill("12");
    await page.getByText("매수 주문").click();
    await page.getByText("모의 주문 확정").click();
    await expect(page.getByText("부분 체결")).toBeVisible();
    await expect(other.getByText("부분 체결")).toBeVisible({ timeout: 5000 });
    await expect(page.getByText("9,262,000", { exact: false })).toBeVisible();
    await page.reload();
    await expect(page.getByText("35주", { exact: true })).toBeVisible();
    await page.getByText("긴급 중지").click();
    await expect(page.getByText("중지 해제")).toBeVisible();
    await page.getByText("잔량 취소").click();
    await expect(page.getByText("취소", { exact: true })).toBeVisible();
    await page.getByText("주식 거래", { exact: true }).click();
    await expect(page.getByText("매수 주문")).toBeDisabled();
    page.once("dialog", (d) => d.accept());
    await page.getByText("중지 해제").click();
    await page.getByRole("button", { name: "매도", exact: true }).click();
    await page.getByLabel("주문 유형").selectOption("limit");
    await page.getByLabel("지정가 (원)").fill("74000");
    await page.getByText("매도 주문").click();
    await page.getByText("모의 주문 확정").click();
    await expect(page.getByText("미체결", { exact: true })).toBeVisible();
    await page.getByText("잔량 취소").click();
    await expect(page.getByText("잔량 취소")).toHaveCount(0);
    await page.getByLabel("테마 전환").click();
    await page.setViewportSize({ width: 390, height: 844 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(390);
    await page.getByLabel("로그아웃").click();
    await expect(page.getByLabel("비밀번호")).toBeVisible();
  } finally {
    manage(
      `from django.contrib.auth.models import User; User.objects.filter(username="${username}").update(is_active=False)\n`,
    );
  }
});

test("모의 분할 매수 실행과 중지", async ({ page }) => {
  const username = "e2e-" + randomUUID();
  const password = randomUUID();
  const manage = (script: string) =>
    execFileSync(
      "docker",
      ["compose", "exec", "-T", "api", "python", "src/manage.py", "shell"],
      { input: script },
    );
  manage(
    `from django.contrib.auth.models import User; User.objects.create_user("${username}",password="${password}")\n`,
  );
  try {
    await page.goto("/");
    await page.getByLabel("사용자 이름").fill(username);
    await page.getByLabel("비밀번호").fill(password);
    await page.getByRole("button", { name: "로그인", exact: true }).click();
    await expect(page.getByText("연결됨")).toBeVisible();
    await page
      .getByRole("navigation")
      .getByText("자동매매", { exact: true })
      .click();
    page.once("dialog", (dialog) => dialog.accept());
    await page.getByText("모의 전략 시작").click();
    await expect(page.getByText("0/3회", { exact: false })).toBeVisible();
    manage(
      `from execution.models import Plan; from django.utils import timezone; Plan.objects.filter(account__user__username="${username}").update(due=timezone.now())\n`,
    );
    await expect(page.getByText("1/3회", { exact: false })).toBeVisible({
      timeout: 18000,
    });
    await page.getByText("전략 전체 중지").click();
    await expect(page.getByText("중지", { exact: true })).toBeVisible();
    manage(
      `from execution.models import Plan; p=Plan.objects.get(account__user__username="${username}"); assert p.status=="STOPPED" and p.orders.count()==1\n`,
    );
  } finally {
    manage(
      `from django.contrib.auth.models import User; User.objects.filter(username="${username}").update(is_active=False)\n`,
    );
  }
});
