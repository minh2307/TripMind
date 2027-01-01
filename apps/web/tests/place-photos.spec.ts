import { expect, fulfillApi, test, tripId } from "./fixtures";

const trip = (title: string, cover_province_code: string | null, id: string) => ({
  id, title, cover_province_code, start_date: "2027-01-02", end_date: "2027-01-03", transport_mode: "CAR", stop_count: 1, active_share_count: 0,
});

test.beforeEach(async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("https://images.unsplash.com/**", (route) => route.abort());
});

test("a trip card shows its own province with photo credit, or no photo", async ({ page, traveler }) => {
  await page.route("**/api/v1/guide/**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/trips", (route) => fulfillApi(route, { items: [
    trip("Sài Gòn một ngày", "79", tripId),
    trip("Chưa có ảnh", "12", "11111111-1111-4111-8111-111111111112"),
    trip("Chưa có điểm dừng", null, "11111111-1111-4111-8111-111111111113"),
  ] }));
  await page.goto("/trips");
  const card = (name: string) => page.getByRole("article").filter({ has: page.getByRole("heading", { name }) });
  await expect(card("Sài Gòn một ngày").getByRole("img", { name: "Trung tâm TP.HCM" })).toHaveCount(1);
  await expect(card("Sài Gòn một ngày").getByRole("link", { name: "Peter Nguyen" })).toHaveAttribute("href", /unsplash\.com\/@.+utm_source=tripmind/);
  await expect(card("Chưa có ảnh").getByRole("img")).toHaveCount(0);
  await expect(card("Chưa có điểm dừng").getByRole("img")).toHaveCount(0);
});

test("only the place itself gets its photo in explore", async ({ page, traveler }) => {
  const place = (canonical_name: string, index: number) => ({
    destination_id: `10000000-0000-4000-8000-00000000000${index}`, canonical_name, category: "CULTURE", latitude: 10.77, longitude: 106.69,
    province_code: "79", verification_status: "VERIFIED", data_quality_score: 90,
  });
  await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, { items: [] }));
  for (const item of [place("Dinh Độc Lập", 1), place("Dinh Độc Lập 2", 2)]) {
    await page.route(`**/api/v1/destinations/${item.destination_id}`, (route) => fulfillApi(route, item));
  }
  await page.goto("/explore?poi=10000000-0000-4000-8000-000000000001");
  await expect(page.getByRole("img", { name: "Dinh Độc Lập" })).toHaveCount(1);
  await page.goto("/explore?poi=10000000-0000-4000-8000-000000000002");
  await expect(page.getByText("Đang chọn trên bản đồ")).toBeVisible();
  await expect(page.getByRole("img", { name: "Dinh Độc Lập" })).toHaveCount(0);
});
