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
    const food = budget.locator("form > div").filter({ has: page.getByRole("progressbar", { name: "Ngân sách Ăn uống" }) });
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

test("group expense selects members, validates exact VND, and displays server splits and paid history", async ({ page, traveler }) => {
  const members = [
    { id: "00000000-0000-4000-8000-000000000001", display_name: "An" },
    { id: "00000000-0000-4000-8000-000000000002", display_name: "Bình" },
    { id: "00000000-0000-4000-8000-000000000003", display_name: "Chi" },
  ];
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
    id: tripId, owner_user_id: tripId, title: "Group trip", start_date: "2026-12-27",
    end_date: "2026-12-28", transport_mode: "CAR", stops: [], route_segments: [],
    total_distance_km: 0, total_duration_minutes: 0,
  }));
  const finance = `**/api/v1/finance/trips/${tripId}`;
  await page.route(`${finance}/members`, (route) => fulfillApi(route, { items: members }));
  await page.route(`${finance}/budgets`, (route) => fulfillApi(route, {
    categories: [], total_limit_vnd: 0, total_spent_vnd: 0, total_remaining_vnd: 0,
    overall_utilization_pct: 0, overall_alert_status: "OK",
  }));
  let submissions = 0;
  await page.route(`${finance}/settlements`, (route) => fulfillApi(route, {
    member_balances: members.map((member) => ({
      member_id: member.id, display_name: member.display_name, net_balance_vnd: 0,
    })),
    zero_sum_balance_vnd: 0,
    settlements: [
      { id: "paid", debtor_name: "Bình", creditor_name: "An", amount_vnd: 99, is_settled: true },
      ...(submissions ? [{ id: "open", debtor_name: "Bình", creditor_name: "An", amount_vnd: 51, is_settled: false }] : []),
    ],
  }));
  await page.route(`${finance}/group-expenses`, async (route) => {
    const body = route.request().postDataJSON();
    submissions += 1;
    expect(body).toEqual(submissions === 1 ? {
      payer_member_id: members[0].id, title: "Vé", amount_vnd: 101, split_mode: "CUSTOM",
      custom_splits: [{ member_id: members[0].id, amount_vnd: 50 }, { member_id: members[1].id, amount_vnd: 51 }],
    } : {
      payer_member_id: members[0].id, title: "Ăn trưa", amount_vnd: 101, split_mode: "EQUAL",
      participant_member_ids: [members[0].id, members[1].id],
    });
    await fulfillApi(route, {
      expense: { title: body.title },
      splits: submissions === 1 ? body.custom_splits : [
        { member_id: members[0].id, amount_vnd: 51 }, { member_id: members[1].id, amount_vnd: 50 },
      ],
      zero_sum_balance_check: 0,
    });
  });

  await page.goto(`/trips/${tripId}`);
  await page.getByRole("button", { name: "Ngân sách và chia tiền" }).click();
  const form = page.getByRole("group", { name: "Người tham gia chia tiền" });
  await form.getByRole("checkbox", { name: "Chi", exact: true }).uncheck();
  await page.getByLabel("Nội dung chi chung").fill("Vé");
  await page.getByLabel("Số tiền chi chung (VND)").fill("101");
  await page.getByLabel("Cách chia").selectOption("CUSTOM");
  await page.getByLabel("Phần của An (VND)").fill("50");
  await page.getByLabel("Phần của Bình (VND)").fill("50");
  await page.getByRole("button", { name: "Lưu chia tùy chỉnh" }).click();
  await expect(page.getByText(/Tổng phần chia phải bằng/)).toBeVisible();
  expect(submissions).toBe(0);
  await page.getByLabel("Phần của Bình (VND)").fill("51");
  await page.getByRole("button", { name: "Lưu chia tùy chỉnh" }).click();
  await expect(page.getByRole("list", { name: "Phần chia đã lưu" })).toContainText("Bình: 51 ₫");
  await expect(page.getByRole("region", { name: "Lịch sử đã thanh toán" })).toContainText("99 ₫");
  await expect(page.getByRole("region", { name: "Cần chuyển khoản" })).not.toContainText("99 ₫");

  await page.getByLabel("Cách chia").selectOption("EQUAL");
  await page.getByLabel("Nội dung chi chung").fill("Ăn trưa");
  await page.getByLabel("Số tiền chi chung (VND)").fill("101");
  await page.getByRole("button", { name: "Chia đều chi phí" }).click();
  await expect(page.getByRole("list", { name: "Phần chia đã lưu" })).toContainText("An: 51 ₫");
  await expect(page.getByRole("list", { name: "Phần chia đã lưu" })).toContainText("Bình: 50 ₫");
});
