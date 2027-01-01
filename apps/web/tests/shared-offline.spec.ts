import { expect, test } from "./fixtures";

test("public share can reload offline without persisting sensitive payload fields or hiding online revocation", async ({ page, context }) => {
  const shareToken = "fixture-live-share-token";
  const url = `/shared/${shareToken}`;
  let status = 200;
  await page.addInitScript(() => {
    if (!sessionStorage.getItem("fixture-session-started")) {
      localStorage.setItem("tripmind_token", "offline-session-fixture");
      sessionStorage.setItem("fixture-session-started", "1");
    }
  });
  await page.route("**/api/v1/auth/me", (route) => route.abort("internetdisconnected"));
  await page.route("**/api/v1/demo/shared-trips/**", (route) => route.fulfill({ status: 404, json: {} }));
  await page.route("**/api/v1/guide/live-shared/*", async (route) => {
    expect(route.request().headers().authorization).toBeUndefined();
    await route.fulfill({
      status,
      json: status === 200 ? {
        title: "Chuyến đi cuối tuần",
        version: 1,
        pickup_pin_label: "Sảnh Bảo tàng Chăm",
        pickup_pin_lat: 16.06,
        pickup_pin_lng: 108.22,
        meeting_time_text: "07:30",
        active_stops_json: [{ canonical_name: "Cầu Rồng", time_slot: "09:00", note: "guest@example.test" }],
        owner_user_id: "private-owner-id",
        expenses: [{ amount_vnd: 12719 }],
        share_token: shareToken,
      } : {},
    });
  });
  await page.route("**/api/v1/shared/*/weather", (route) => route.fulfill({ status: 404, json: {} }));

  await page.goto(url);
  await expect(page.getByRole("heading", { name: "Chuyến đi cuối tuần" })).toBeVisible();
  await page.getByRole("button", { name: "Lưu để xem khi mất mạng" }).click();
  await expect(page.getByText(/Đã lưu.*để xem khi mất mạng/)).toBeVisible();

  const stored = await page.evaluate(() => JSON.stringify({ ...localStorage }));
  for (const forbidden of [shareToken, "guest@example.test", "private-owner-id", "12719"]) {
    expect(stored).not.toContain(forbidden);
  }
  expect(stored).toContain("offline-session-fixture");
  await context.setOffline(true);
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.getByRole("heading", { name: "Chuyến đi cuối tuần" })).toBeVisible();
  await expect(page.getByText(/Bản đã lưu/)).toBeVisible();
  await expect(page.getByText(/Sảnh Bảo tàng Chăm.*07:30/)).toBeVisible();
  await expect(page.getByText("Cầu Rồng")).toBeVisible();
  await expect(page.getByText(/guest@example.test/)).toHaveCount(0);

  await context.setOffline(false);
  status = 410;
  await page.reload();
  await expect(page.getByRole("heading", { name: "Liên kết đã hết hạn" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Chuyến đi cuối tuần" })).toHaveCount(0);
  expect(await page.evaluate(() => localStorage.getItem("tripmind_token"))).toBe("offline-session-fixture");
  status = 200;
  await page.reload();
  await page.getByRole("button", { name: "Lưu để xem khi mất mạng" }).click();
  await expect(page.getByText(/Đã lưu.*để xem khi mất mạng/)).toBeVisible();
  status = 404;
  await page.reload();
  await expect(page.getByRole("heading", { name: "Không tìm thấy lịch trình" })).toBeVisible();
});
