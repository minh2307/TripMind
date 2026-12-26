import { expect, fulfillApi, test, tripId } from "./fixtures";

test("trip knowledge refuses unsupported questions, retries provider errors and opens the cited POI", async ({ page, traveler }) => {
  const poi = {
    destination_id: "10000000-0000-4000-8000-000000000001", canonical_name: "Bảo tàng Chăm",
    latitude: 16.06, longitude: 108.22, category: "CULTURE", province_code: "48",
    verification_status: "VERIFIED", data_quality_score: 95, primary_source: "fixture",
  };
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [], total: 0 }));
  await page.route(`**/api/v1/destinations/${poi.destination_id}`, (route) => fulfillApi(route, poi));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
    id: tripId, owner_user_id: tripId, title: "Đà Nẵng", start_date: "2026-12-27",
    end_date: "2026-12-28", transport_mode: "CAR", route_segments: [],
    total_distance_km: 0, total_duration_minutes: 0,
    stops: [{ ...poi, day_number: 1, stop_order: 1, duration_minutes: 60 }],
  }));
  let calls = 0;
  await page.route("**/api/v1/ai/knowledge-query", async (route) => {
    calls += 1;
    expect(route.request().postDataJSON()).toMatchObject({
      province_code: "48",
      question: calls === 1 ? "Lịch chiếu phim tại bảo tàng?" : "Bảo tàng Chăm ở đâu?",
    });
    if (calls === 2) return route.fulfill({ status: 503, json: { detail: "Trợ lý đang bận" } });
    await fulfillApi(route, calls === 1 ? {
      answer: "Chưa có lịch chiếu phim trong dữ liệu.", grounded: false, refused_out_of_scope: true, citations: [],
    } : {
      answer: "Bạn có thể ghé Bảo tàng Chăm.", grounded: true, refused_out_of_scope: false,
      citations: [{ destination_id: poi.destination_id, canonical_name: poi.canonical_name }],
    });
  });

  await page.goto(`/trips/${tripId}`);
  await page.getByRole("button", { name: "Hỏi đáp về điểm đến" }).click();
  const question = page.getByLabel("Câu hỏi về điểm đến");
  await question.fill("Lịch chiếu phim tại bảo tàng?");
  await page.getByRole("button", { name: "Hỏi trợ lý" }).click();
  await expect(page.getByText("Chưa đủ thông tin để trả lời")).toBeVisible();
  await question.fill("Bảo tàng Chăm ở đâu?");
  await page.getByRole("button", { name: "Hỏi trợ lý" }).click();
  await expect(page.getByText("Trợ lý đang bận")).toBeVisible();
  await expect(page.getByText("Chưa có lịch chiếu phim trong dữ liệu.")).toHaveCount(0);
  await page.getByRole("button", { name: "Thử lại" }).click();
  await page.getByRole("link", { name: "Bảo tàng Chăm" }).click();
  await expect(page).toHaveURL(new RegExp(`/explore\\?poi=${poi.destination_id}$`));
  await expect(page.getByRole("region", { name: "Danh sách địa điểm" }).getByRole("heading", { name: "Bảo tàng Chăm" })).toBeVisible();
});
