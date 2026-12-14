import { expect, fulfillApi, test, tripId } from "./fixtures";

for (const [percent, spentVnd, status, label, color, borderColor] of [
  [79.99, 1_599_800, "OK", "Trong ngân sách", "rgb(0, 101, 145)", "rgb(190, 200, 210)"],
  [80, 1_600_000, "WARNING_80_PERCENT", "Sắp hết ngân sách", "rgb(234, 179, 8)", "rgb(253, 224, 71)"],
  [85, 1_700_000, "WARNING_80_PERCENT", "Sắp hết ngân sách", "rgb(234, 179, 8)", "rgb(253, 224, 71)"],
  [100, 2_000_000, "BUDGET_EXCEEDED", "Đã chạm hạn mức", "rgb(186, 26, 26)", "rgb(186, 26, 26)"],
  [125, 2_500_000, "BUDGET_EXCEEDED", "Đã chạm hạn mức", "rgb(186, 26, 26)", "rgb(186, 26, 26)"],
] as const) {
  test(`budget at ${percent}% reflects backend status and progress`, async ({ page, traveler }) => {
    const limitVnd = 2_000_000;
    const remainingVnd = limitVnd - spentVnd;
    await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
    await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [] }));
    await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
      id: tripId,
      owner_user_id: tripId,
      title: "Safety trip",
      start_date: "2026-12-12",
      end_date: "2026-12-13",
      transport_mode: "CAR",
      stops: [],
      route_segments: [],
      total_distance_km: 0,
      total_duration_minutes: 0,
    }));
    const financeUrl = `**/api/v1/finance/trips/${tripId}`;
    await page.route(`${financeUrl}/members`, (route) => fulfillApi(route, { items: [] }));
    await page.route(`${financeUrl}/settlements`, (route) => fulfillApi(route, {
      member_balances: [], settlements: [], zero_sum_balance_vnd: 0,
    }));
    await page.route(`${financeUrl}/budgets`, (route) => fulfillApi(route, {
      currency: "VND",
      total_limit_vnd: limitVnd,
      total_spent_vnd: spentVnd,
      total_remaining_vnd: remainingVnd,
      overall_utilization_pct: percent,
      overall_alert_status: status,
      categories: ["ACCOMMODATION", "FOOD", "ACTIVITY", "TRANSPORT"].map((category) => ({
        category,
        limit_vnd: category === "FOOD" ? limitVnd : 0,
        spent_vnd: category === "FOOD" ? spentVnd : 0,
        remaining_vnd: category === "FOOD" ? remainingVnd : 0,
        utilization_pct: category === "FOOD" ? percent : 0,
        alert_status: category === "FOOD" ? status : "OK",
      })),
    }));

    await page.goto(`/trips/${tripId}`);
    await expect(page.getByText("Du khách", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Ngân sách và chia tiền" }).click();

    const budget = page.getByRole("heading", { name: "Ngân sách chuyến đi", exact: true }).locator("../..");
    const food = budget.locator("form > div").filter({ has: page.getByText("Ăn uống", { exact: true }) });
    await expect(food.getByRole("spinbutton")).toHaveValue(String(limitVnd));
    await expect(food).toContainText(label);
    await expect(food).toHaveCSS("border-top-color", borderColor);
    if (percent === 85) {
      await expect(budget).toContainText("1.700.000 ₫ / 2.000.000 ₫ (85%)");
    }

    const progress = food.getByRole("progressbar", { name: "Ngân sách Ăn uống" });
    const filledPercent = Math.min(percent, 100);
    await expect(progress).toHaveAttribute("aria-valuenow", String(filledPercent));
    await expect(progress).toHaveAttribute("aria-valuetext", `${percent}%`);
    const fill = progress.locator(":scope > div");
    await expect(fill).toHaveAttribute("style", `width: ${filledPercent}%;`);
    await expect(fill).toHaveCSS("background-color", color);
  });
}
