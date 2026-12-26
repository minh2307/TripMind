import { expect, fulfillApi, test, tripId } from "./fixtures";

test("feedback failure keeps content and retry uses the same event identity", async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, {
    total: 1,
    items: [{ destination_id: tripId, canonical_name: "Chùa Biển", latitude: 16.05,
      longitude: 108.2, category: "CULTURE", province_code: "48", primary_source: "TEST",
      verification_status: "UNVERIFIED", data_quality_score: 55 }],
  }));
  const keys: string[] = [];
  await page.route(`**/api/v1/destinations/${tripId}/feedback`, async (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    if (keys.length === 1) {
      await route.fulfill({ status: 503, json: { detail: "Chưa xác nhận gửi. Vui lòng thử lại." } });
    } else if (keys.length === 2) {
      await route.fulfill({ status: 202, json: { status: "pending", event_id: keys[0] } });
    } else {
      await fulfillApi(route, { status: "queued", event_id: keys[0] });
    }
  });
  await page.goto("/explore");
  await page.getByRole("button", { name: "Báo sai sót" }).click();
  const note = page.getByPlaceholder("Mô tả thông tin bạn muốn góp ý...");
  await note.fill("Đóng cửa vào thứ hai");
  await page.getByRole("button", { name: "Gửi phản hồi" }).click();
  await expect(page.getByText("Chưa xác nhận gửi. Vui lòng thử lại.")).toBeVisible();
  await expect(note).toHaveValue("Đóng cửa vào thứ hai");
  expect(keys[0]).toMatch(/^[0-9a-f-]{36}$/);
  await page.getByRole("button", { name: "Gửi phản hồi" }).click();
  await expect(page.getByText(/Đang chờ xác nhận/)).toBeVisible();
  await expect(note).toHaveValue("Đóng cửa vào thứ hai");
  expect(keys[1]).toBe(keys[0]);
  await page.getByRole("button", { name: "Gửi phản hồi" }).click();
  await expect(page.getByText(/Đã gửi phản hồi vào hàng chờ/)).toBeVisible();
  expect(keys[2]).toBe(keys[0]);
});
