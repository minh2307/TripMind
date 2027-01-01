import { expect, fulfillApi, test, tripId } from "./fixtures";

const stops = ["Cầu Rồng", "Bảo tàng Chăm", "Biển Mỹ Khê"].map((canonical_name, index) => ({
  destination_id: `10000000-0000-4000-8000-00000000000${index}`,
  canonical_name,
  category: "ATTRACTION",
  latitude: 16.05 + index * 0.01,
  longitude: 108.22 + index * 0.01,
  province_code: "48",
  verification_status: "VERIFIED",
  data_quality_score: 90,
  day_number: 1,
  stop_order: index + 1,
  planned_time: "09:00",
  duration_minutes: 60,
}));

const trip = {
  id: tripId,
  owner_user_id: tripId,
  title: "Đà Nẵng cuối tuần",
  start_date: "2026-12-27",
  end_date: "2026-12-28",
  transport_mode: "CAR",
  created_at: "2026-12-26T00:00:00Z",
  stops,
  route_segments: [],
  total_distance_km: 8,
  total_duration_minutes: 15,
  routing_status: "OK",
};

test.beforeEach(async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [] }));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
});

test("saving trip metadata renders the recomputed route and dates", async ({ page, traveler }) => {
  await page.route(`**/api/v1/trips/${tripId}`, async (route) => {
    if (route.request().method() === "GET") return fulfillApi(route, trip);
    expect(route.request().method()).toBe("PATCH");
    expect(route.request().postDataJSON()).toEqual({
      title: "Đi bộ Đà Nẵng",
      start_date: "2026-12-29",
      end_date: "2026-12-30",
      transport_mode: "WALKING",
    });
    await fulfillApi(route, {
      ...trip, ...route.request().postDataJSON(), total_distance_km: 6, total_duration_minutes: 70,
    });
  });
  await page.goto(`/trips/${tripId}`);
  await page.getByRole("button", { name: "Sửa thông tin chuyến đi" }).click();
  await page.getByLabel("Tên chuyến đi").fill("Đi bộ Đà Nẵng");
  await page.getByLabel("Ngày bắt đầu").fill("2026-12-29");
  await page.getByLabel("Ngày kết thúc").fill("2026-12-30");
  await page.getByLabel("Phương tiện").selectOption("WALKING");
  await page.getByRole("button", { name: "Lưu thông tin" }).click();
  await expect(page.getByRole("heading", { name: "Đi bộ Đà Nẵng" })).toBeVisible();
  await expect(page.getByText("29/12/2026 → 30/12/2026 • Đi bộ • 6 km • 70 phút")).toBeVisible();
});

test("dragging three Gold stops replaces stale route data and can retry a routing outage", async ({ page, traveler }) => {
  await page.addInitScript(() => {
    const postMessage = Worker.prototype.postMessage;
    Worker.prototype.postMessage = function (message, options) {
      if (message?.data?.source === "tripmind-route-line" && typeof message.data.data === "string") {
        document.body.dataset.routeGeometry = message.data.data;
      }
      Reflect.apply(postMessage, this, [message, options]);
    };
  });
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, trip));
  let finishFirstRoute!: () => void;
  const pending = new Promise<void>((resolve) => { finishFirstRoute = resolve; });
  let calls = 0;
  await page.route(`**/api/v1/trips/${tripId}/stops`, async (route) => {
    expect(route.request().method()).toBe("PUT");
    const ordered = [stops[1], stops[2], stops[0]].map((stop, index) => ({ ...stop, stop_order: index + 1 }));
    expect(route.request().postDataJSON().stops).toMatchObject(
      ordered.map(({ destination_id, stop_order }) => ({ destination_id, stop_order })),
    );
    calls += 1;
    if (calls === 1) {
      await pending;
      return fulfillApi(route, {
        stops: ordered, route_segments: [], total_distance_km: null, total_duration_minutes: null,
        routing_status: "ROUTING_UNAVAILABLE",
      });
    }
    await fulfillApi(route, {
      stops: ordered, route_segments: [{
        from_destination_id: stops[1].destination_id,
        to_destination_id: stops[2].destination_id,
        routing_engine: "valhalla", routing_status: "OK", distance_km: 3, duration_minutes: 5,
        geometry: { type: "LineString", coordinates: [[108.23, 16.06], [108.235, 16.065], [108.24, 16.07]] },
      }],
      total_distance_km: 3, total_duration_minutes: 5, routing_status: "OK",
    });
  });
  await page.goto(`/trips/${tripId}`);
  const first = page.getByRole("group", { name: "Cầu Rồng" });
  const last = page.getByRole("group", { name: "Biển Mỹ Khê" });
  await first.getByTitle("Kéo để đổi thứ tự").dragTo(last);
  try {
    await expect(page.getByRole("status").filter({ hasText: "Đang tính lại tuyến đường" })).toBeVisible();
    await expect(page.getByText("8 km", { exact: true })).toHaveCount(0);
  } finally {
    finishFirstRoute();
  }
  await expect(page.getByRole("alert").filter({ hasText: "Chưa tính được tuyến đường" })).toBeVisible();
  await page.getByRole("button", { name: "Lưu lộ trình" }).click();
  await expect(page.getByText("3 km • 5 phút", { exact: true })).toBeVisible();
  await expect(page.getByRole("group", { name: /Bảo tàng Chăm|Biển Mỹ Khê|Cầu Rồng/ }).getByRole("heading"))
    .toHaveText(["Bảo tàng Chăm", "Biển Mỹ Khê", "Cầu Rồng"]);
  await expect(page.locator("body")).toHaveAttribute("data-route-geometry", JSON.stringify({
    type: "FeatureCollection",
    features: [{
      type: "Feature", properties: {},
      geometry: { type: "LineString", coordinates: [[108.23, 16.06], [108.235, 16.065], [108.24, 16.07]] },
    }],
  }));
});
