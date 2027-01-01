import { expect, fulfillApi, test, tripId } from "./fixtures";

test("planner uses lodging inputs and saves the chosen Gold stops into a shareable trip", async ({ page, traveler }) => {
  const place = {
    destination_id: "10000000-0000-4000-8000-000000000001", canonical_name: "Bảo tàng Chăm",
    category: "CULTURE", latitude: 16.06, longitude: 108.22, province_code: "48",
    verification_status: "VERIFIED", data_quality_score: 90,
    day_number: 1, stop_order: 1, planned_time: "09:00", duration_minutes: 90,
  };
  const backup = { ...place, canonical_name: "Bảo tàng Đà Nẵng",
    destination_id: "10000000-0000-4000-8000-000000000002" };
  const nearby = { ...place, canonical_name: "Cầu Rồng", distance_km: 0.8,
    destination_id: "10000000-0000-4000-8000-000000000003" };
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [], total: 0 }));
  await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/demo/agent/plan", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      stay_lat: 16.061, stay_lng: 108.221, free_time_minutes: 60, num_days: 2,
    });
    return fulfillApi(route, {
      status: "PROPOSED", transport_mode: "CAR", num_days: 2, stops: [place], route_segments: [],
      plan_b_alternatives: [backup], free_time_suggestions: [nearby],
    });
  });

  const trip = {
    id: tripId, owner_user_id: tripId, title: "Đi Đà Nẵng", start_date: "2026-12-27",
    end_date: "2026-12-28", transport_mode: "CAR", stops: [backup], route_segments: [],
    total_distance_km: 0, total_duration_minutes: 0,
  };
  await page.route("**/api/v1/trips", (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({
      title: "Đi Đà Nẵng", start_date: "2026-12-27", end_date: "2026-12-28", transport_mode: "CAR",
      stops: [{ destination_id: backup.destination_id, day_number: 1, stop_order: 1,
        planned_time: "09:00", duration_minutes: 90 }],
    });
    return fulfillApi(route, trip);
  });
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, trip));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
  await page.route(`**/api/v1/trips/${tripId}/share`, (route) => fulfillApi(route, { share_url: "/shared/fixture-plan" }));
  await page.goto("/explore");
  await expect(page.getByText("Du khách", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Lên lịch trình", exact: true }).click();
  await page.getByLabel("Số ngày").fill("2");
  await page.getByText("Gợi ý gần nơi lưu trú", { exact: true }).click();
  await page.getByLabel("Vĩ độ nơi lưu trú").fill("16.061");
  await page.getByLabel("Kinh độ nơi lưu trú").fill("108.221");
  await page.getByLabel("Thời gian rảnh (phút)").fill("60");
  await page.getByRole("button", { name: "Gợi ý lịch trình" }).click();
  await expect(page.getByRole("link", { name: "Cầu Rồng" })).toHaveAttribute("href", `/explore?poi=${nearby.destination_id}`);
  await page.getByRole("button", { name: "Thay điểm đầu bằng Bảo tàng Đà Nẵng" }).click();
  await page.getByLabel("Tên chuyến đi").fill("Đi Đà Nẵng");
  await page.getByLabel("Ngày bắt đầu").fill("2026-12-27");
  await page.getByRole("button", { name: "Lưu và mở chuyến đi" }).click();
  await expect(page).toHaveURL(new RegExp(`/trips/${tripId}$`));
  await expect(page.getByRole("heading", { name: "Bảo tàng Đà Nẵng" })).toBeVisible();
  await page.getByRole("button", { name: "Chia sẻ tuyến đi" }).click();
  await expect(page.getByRole("link", { name: "/shared/fixture-plan" })).toBeVisible();
});

test("planner outage leaves a manual path to selecting a Gold stop", async ({ page, traveler }) => {
  const poi = {
    destination_id: tripId, canonical_name: "Ngũ Hành Sơn", category: "CULTURE",
    latitude: 16.01, longitude: 108.26, province_code: "48", data_quality_score: 95,
  };
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [poi] }));
  await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/guide/templates", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/demo/agent/plan", (route) => route.fulfill({
    status: 503, json: { error_code: "AI_UNAVAILABLE", detail: "Trợ lý tạm thời không khả dụng" },
  }));
  await page.route("**/api/v1/trips", (route) => fulfillApi(route,
    route.request().method() === "POST" ? { id: tripId } : { items: [] }));
  const trip = {
    id: tripId, title: "Chuyến đi tự chọn", start_date: "2026-12-27", end_date: "2026-12-28",
    transport_mode: "CAR", stops: [], route_segments: [], total_distance_km: 0, total_duration_minutes: 0,
  };
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, trip));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
  await page.route(`**/api/v1/trips/${tripId}/stops`, (route) => {
    expect(route.request().postDataJSON().stops).toMatchObject([{ destination_id: tripId, stop_order: 1 }]);
    return fulfillApi(route, { ...trip, stops: [{ ...poi, day_number: 1, stop_order: 1, duration_minutes: 60 }] });
  });
  await page.goto("/explore");
  await expect(page.getByText("Du khách", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Lên lịch trình", exact: true }).click();
  await page.getByRole("button", { name: "Gợi ý lịch trình" }).click();
  await expect(page.getByText("Trợ lý tạm thời không khả dụng")).toBeVisible();
  await page.getByRole("link", { name: "Lập chuyến đi thủ công" }).click();
  await page.getByRole("button", { name: "+ Tạo tuyến đi mới" }).click();
  await page.getByLabel("Tên tuyến đi").fill(trip.title);
  await page.getByLabel("Ngày bắt đầu").fill(trip.start_date);
  await page.getByLabel("Ngày kết thúc").fill(trip.end_date);
  await page.getByRole("button", { name: "Tạo", exact: true }).click();
  await page.getByRole("button", { name: "+ Thêm", exact: true }).click();
  await page.getByRole("button", { name: "Lưu lộ trình" }).click();
  await expect(page.getByRole("group", { name: poi.canonical_name })).toBeVisible();
  await expect(page.getByText("Đã lưu thứ tự điểm dừng.")).toBeVisible();
});

test("the plan shows opening-hours conflicts and sums up places without hours", async ({ page, traveler }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => route.fulfill({ json: { items: [], page: 1, page_size: 100, total: 0 } }));
  await page.route("**/api/v1/weather**", (route) => route.abort());
  await page.route("**/api/v1/demo/agent/plan", (route) => route.fulfill({
    json: {
      transport_mode: "CAR", num_days: 1, route_segments: [], plan_b_alternatives: [], free_time_suggestions: [],
      stops: [{ destination_id: "10000000-0000-4000-8000-000000000001", canonical_name: "Bảo tàng Hà Nội", category: "CULTURE",
        latitude: 21, longitude: 105.8, province_code: "01", verification_status: "VERIFIED", day_number: 1, planned_time: "14:00" }],
      feasibility: { warnings: ["Bảo tàng Hà Nội: không mở cửa lúc 14:00 vào T2.", "Quán A: chưa có giờ mở cửa xác minh.", "Quán B: chưa có giờ mở cửa xác minh."] },
    },
  }));
  await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, { items: [] }));
  await page.goto("/explore");
  await expect(page.getByText("Du khách", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Lên lịch trình", exact: true }).click();
  await page.getByRole("button", { name: "Gợi ý lịch trình" }).click();
  await expect(page.getByText("Bảo tàng Hà Nội: không mở cửa lúc 14:00 vào T2.")).toBeVisible();
  await expect(page.getByText(/^2 điểm chưa có giờ mở cửa xác minh/)).toBeVisible();
  await expect(page.getByText(/Quán A/)).toHaveCount(0);
});
