import { expect, fulfillApi, test, tripId } from "./fixtures";

const trip = {
  id: tripId, owner_user_id: tripId, title: "Đà Nẵng cuối tuần", start_date: "2027-01-02", end_date: "2027-01-03",
  transport_mode: "CAR", created_at: "2026-12-26T00:00:00Z", route_segments: [], total_distance_km: 8,
  total_duration_minutes: 15, routing_status: "OK",
  stops: [["Cầu Rồng", 1, "20:00", "Xem rồng phun lửa"], ["Bảo tàng Chăm", 2, "08:30", null]].map(([name, day, time, note], index) => ({
    destination_id: `10000000-0000-4000-8000-00000000000${index}`, canonical_name: name, category: "CULTURE",
    latitude: 16.05, longitude: 108.22, province_code: "48", day_number: day, stop_order: 1, planned_time: time,
    duration_minutes: 60, note,
  })),
};
const key = `tripmind_offline_trip_${tripId}`;

test.beforeEach(async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [] }));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, trip));
});

test("a saved trip opens again without a connection after its page was closed", async ({ page, context, traveler }) => {
  await page.goto(`/trips/${tripId}`);
  await expect(page.getByRole("heading", { name: trip.title })).toBeVisible();
  await page.getByText("Lưu để xem khi mất mạng").click();
  await expect(page.getByText(/Đã lưu lịch trình/)).toBeVisible();

  const reopened = await context.newPage();
  await page.close();
  await context.setOffline(true);
  await reopened.goto(`/trips/${tripId}`, { waitUntil: "domcontentloaded" });
  await expect(reopened.getByRole("heading", { name: trip.title })).toBeVisible();
  await expect(reopened.getByText("02/01/2027 → 03/01/2027")).toBeVisible();
  await expect(reopened.getByRole("heading", { name: "Ngày 2" })).toBeVisible();
  await expect(reopened.getByText("20:00 • Cầu Rồng • Xem rồng phun lửa")).toBeVisible();

  // Signed out on this device: the trip stays private.
  await reopened.evaluate(() => localStorage.removeItem("tripmind_token"));
  await reopened.reload({ waitUntil: "domcontentloaded" });
  await expect(reopened.getByRole("heading", { name: "Không có lịch trình đã lưu" })).toBeVisible();
  await expect(reopened.getByText(/Cầu Rồng/)).toHaveCount(0);
});

test("the offline switch remembers the copy and turning it off deletes the copy", async ({ page, traveler }) => {
  await page.goto(`/trips/${tripId}`);
  const toggle = page.getByLabel("Lưu để xem khi mất mạng");
  await page.getByText("Lưu để xem khi mất mạng").click();
  await expect(toggle).toBeChecked();
  await page.reload();
  await expect(toggle).toBeChecked();
  await page.getByText("Lưu để xem khi mất mạng").click();
  await expect(toggle).not.toBeChecked();
  expect(await page.evaluate((name) => localStorage.getItem(name), key)).toBeNull();
});

test("a browser that cannot keep the page offline says so", async ({ page, traveler }) => {
  await page.addInitScript(() => {
    navigator.serviceWorker.register = () => Promise.reject(new Error("blocked"));
  });
  await page.goto(`/trips/${tripId}`);
  await page.getByText("Lưu để xem khi mất mạng").click();
  await expect(page.getByText(/không lưu được lịch trình/)).toBeVisible();
  await expect(page.getByLabel("Lưu để xem khi mất mạng")).not.toBeChecked();
});

test("signing out removes personal copies and keeps public shared ones", async ({ page, traveler }) => {
  await page.route("**/api/v1/auth/logout", (route) => route.fulfill({ status: 204 }));
  await page.route("**/api/v1/trips", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/guide/**", (route) => fulfillApi(route, { items: [] }));
  await page.goto("/trips");
  await page.evaluate((name) => {
    localStorage.setItem(name, "{}");
    localStorage.setItem("tripmind_offline_trip_shared_abc", "{}");
  }, key);
  await page.getByRole("button", { name: /Đăng xuất/ }).first().click();
  await expect.poll(() => page.evaluate(() => Object.keys(localStorage).filter((name) => name.includes("offline")))).toEqual([
    "tripmind_offline_trip_shared_abc"]);
});
