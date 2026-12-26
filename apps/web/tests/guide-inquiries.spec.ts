import { expect, fulfillApi, test, tripId } from "./fixtures";

const guideId = "20000000-0000-4000-8000-000000000001";
const templateId = "20000000-0000-4000-8000-000000000002";
const inquiryId = "20000000-0000-4000-8000-000000000003";
const poiIds = ["20000000-0000-4000-8000-000000000004", "20000000-0000-4000-8000-000000000005"];
const template = {
  id: templateId, creator_guide_id: guideId, creator_name: "Hướng dẫn viên Linh",
  province_code: "48", title: "Một ngày ở Đà Nẵng", description: null,
  is_published: true, is_verified_local_guide: true, clone_count: 3, stops_json: [],
};
const inquiry = {
  id: inquiryId, guide_user_id: guideId, traveler_user_id: tripId, province_code: "48",
  preferred_date: "2026-12-28", group_size: 5, message: "Muốn tham quan bảo tàng", status: "PENDING",
};

test("guide studio shows owner templates, publishes multiple stops and updates an assigned inquiry", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tripmind_token", "guide-fixture"));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, {
    id: guideId, display_name: "Linh", email: "linh@example.test", role: "TOUR_GUIDE",
  }));
  await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, {
    items: [{ id: tripId, unit_code: "48", name: "Đà Nẵng" }],
  }));
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, {
    items: poiIds.map((destination_id, index) => ({
      destination_id, canonical_name: index ? "Cầu Rồng" : "Bảo tàng Chăm",
      category: "CULTURE", province_code: "48", latitude: 16.06, longitude: 108.22,
    })),
  }));
  await page.route("**/api/v1/weather/forecast?**", (route) => fulfillApi(route, { slots: [] }));
  await page.route("**/api/v1/guide/commission-summary", (route) => fulfillApi(route, {
    is_verified_local_guide: true, commission_tier: "VERIFIED_LOCAL_GUIDE", share_rate_pct: 45,
    total_valid_clicks: 0, total_blocked_self_clicks: 0, total_guide_share_vnd: 0, by_service_group: [],
  }));
  let published = false;
  await page.route("**/api/v1/guide/studio/templates", (route) => fulfillApi(route, {
    items: published ? [template, { ...template, id: tripId, title: "Hai điểm ở Đà Nẵng", clone_count: 0 }] : [template],
  }));
  await page.route("**/api/v1/guide/templates", (route) => {
    if (route.request().method() === "GET") {
      return fulfillApi(route, { items: [{ ...template, title: "Lịch trình của người khác" }] });
    }
    expect(route.request().postDataJSON()).toMatchObject({
      title: "Hai điểm ở Đà Nẵng", province_code: "48", stops: [
        { destination_id: poiIds[0], day_number: 1, time_slot: "09:00" },
        { destination_id: poiIds[1], day_number: 2, time_slot: "10:30" },
      ],
    });
    published = true;
    return fulfillApi(route, { ...template, id: tripId, title: "Hai điểm ở Đà Nẵng" });
  });
  await page.route("**/api/v1/guide/micro-tour-inquiries", (route) => fulfillApi(route, { items: [inquiry] }));
  await page.route(`**/api/v1/guide/micro-tour-inquiries/${inquiryId}/status`, (route) => {
    expect(route.request().method()).toBe("PATCH");
    expect(route.request().postDataJSON()).toMatchObject({ status: "CONTACTED" });
    return fulfillApi(route, { ...inquiry, status: "CONTACTED" });
  });

  await page.goto("/guide/studio");
  await expect(page.getByText(template.title, { exact: true })).toBeVisible();
  await expect(page.getByText("Lịch trình của người khác")).toHaveCount(0);
  await page.getByRole("button", { name: "Tạo Lịch trình thổ địa" }).click();
  await page.getByLabel("Tên lịch trình thổ địa").fill("Hai điểm ở Đà Nẵng");
  await page.getByLabel("Điểm đến 1").selectOption(poiIds[0]);
  await page.getByRole("button", { name: "Thêm điểm dừng" }).click();
  await page.getByLabel("Điểm đến 2").selectOption(poiIds[1]);
  await page.getByLabel("Ngày của điểm 2").fill("2");
  await page.getByLabel("Giờ của điểm 2").fill("10:30");
  await page.getByRole("button", { name: "Xuất bản" }).click();
  await expect(page.getByText("Hai điểm ở Đà Nẵng", { exact: true })).toBeVisible();
  await expect(page.getByText(inquiry.message)).toBeVisible();
  await page.getByRole("button", { name: "Đánh dấu đã liên hệ" }).click();
  await expect(page.getByText("Đã liên hệ", { exact: true })).toBeVisible();
});

test("traveler sends an inquiry to the template guide with the chosen group size", async ({ page, traveler }) => {
  await page.route("**/api/v1/guide/templates", (route) => fulfillApi(route, { items: [template] }));
  await page.route("**/api/v1/trips", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/guide/micro-tour-inquiries", async (route) => {
    if (route.request().method() === "GET") return fulfillApi(route, { items: [] });
    expect(route.request().postDataJSON()).toEqual({
      guide_user_id: guideId, province_code: "48", preferred_date: "2026-12-28",
      group_size: 5, message: "Muốn tham quan bảo tàng",
    });
    await fulfillApi(route, { ...inquiry, non_ota: true });
  });
  await page.goto("/trips");
  await page.getByRole("button", { name: "Liên hệ hướng dẫn viên" }).click();
  await page.getByLabel("Ngày dự kiến").fill("2026-12-28");
  await page.getByLabel("Số khách").fill("5");
  await page.getByLabel("Nội dung yêu cầu").fill("Hi");
  await page.getByRole("button", { name: "Gửi yêu cầu" }).click();
  await expect(page.getByText("Nội dung yêu cầu phải có ít nhất 3 ký tự.")).toBeVisible();
  await page.getByLabel("Nội dung yêu cầu").fill("Muốn tham quan bảo tàng");
  await page.getByRole("button", { name: "Gửi yêu cầu" }).click();
  await expect(page.getByText("Đã gửi yêu cầu đến Hướng dẫn viên Linh.")).toBeVisible();
});
