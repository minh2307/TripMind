import type { Locator } from "@playwright/test";
import { expect, fulfillApi, test, tripId } from "./fixtures";

async function expectAllFormsUseNoValidate(scope: Locator) {
  const forms = scope.locator("form");
  const count = await forms.count();
  expect(count).toBeGreaterThan(0);
  for (let i = 0; i < count; i += 1) {
    await expect(forms.nth(i)).toHaveAttribute("novalidate", "");
  }
  await expect(scope.locator("form [required], form [minlength], form [maxlength], form [pattern], form input[type='email'], form input[min], form input[max]")).toHaveCount(0);
}

test("auth forms disable HTML5 validation and validate login and registration fields", async ({ page }) => {
  let apiCalls = 0;
  await page.route("**/api/v1/auth/**", async (route) => {
    apiCalls += 1;
    await fulfillApi(route, {});
  });

  await page.goto("/login");
  await expectAllFormsUseNoValidate(page.locator("body"));

  await page.getByRole("button", { name: "Đăng nhập" }).last().click();
  await expect(page.getByText("Vui lòng nhập email.")).toBeVisible();
  await expect(page.getByText("Vui lòng nhập mật khẩu.")).toBeVisible();
  expect(apiCalls).toBe(0);

  await page.getByLabel("Email").fill("khong-hop-le");
  await page.getByLabel("Mật khẩu", { exact: true }).fill("123");
  await page.getByRole("button", { name: "Đăng nhập" }).last().click();
  await expect(page.getByText(/Email không đúng định dạng/)).toBeVisible();
  await expect(page.getByText("Mật khẩu phải có ít nhất 8 ký tự.")).toBeVisible();
  expect(apiCalls).toBe(0);

  await page.getByRole("button", { name: "Đăng ký", exact: true }).click();
  await expect(page.getByText(/Email không đúng định dạng/)).toHaveCount(0);
  await page.getByLabel("Họ và tên").fill("A");
  await page.getByRole("button", { name: "Tạo tài khoản" }).click();
  await expect(page.getByText("Họ và tên phải có ít nhất 2 ký tự.")).toBeVisible();
  expect(apiCalls).toBe(0);
});

test("trips creation and stop editing validate without HTML5 constraints", async ({ page, traveler }) => {
  void traveler;
  let createCalls = 0;
  let saveStopsCalls = 0;
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/guide/templates", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/trips", async (route) => {
    if (route.request().method() === "POST") {
      createCalls += 1;
      await fulfillApi(route, { id: tripId });
      return;
    }
    await fulfillApi(route, { items: [] });
  });

  await page.goto("/trips");
  await page.getByRole("button", { name: "+ Tạo tuyến đi mới" }).click();
  await expectAllFormsUseNoValidate(page.locator("body"));

  await page.getByLabel("Ngày bắt đầu").fill("2026-12-25");
  await page.getByLabel("Ngày kết thúc").fill("2026-12-20");
  await page.getByRole("button", { name: "Tạo", exact: true }).click();
  await expect(page.getByText("Vui lòng nhập tên tuyến đi.")).toBeVisible();
  await expect(page.getByText("Ngày kết thúc phải lớn hơn hoặc bằng ngày bắt đầu.")).toBeVisible();
  expect(createCalls).toBe(0);

  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
    id: tripId,
    owner_user_id: tripId,
    title: "Test Trip",
    start_date: "2026-12-20",
    end_date: "2026-12-22",
    transport_mode: "CAR",
    stops: [{
      destination_id: tripId,
      canonical_name: "Bảo tàng Chăm",
      category: "CULTURE",
      latitude: 16.06,
      longitude: 108.22,
      province_code: "48",
      verification_status: "VERIFIED",
      data_quality_score: 95,
      day_number: 1,
      stop_order: 1,
      planned_time: "09:00",
      duration_minutes: 60,
      note: "",
    }],
    route_segments: [],
    total_distance_km: 0,
    total_duration_minutes: 60,
  }));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, {
    status: "UNAVAILABLE", source: "open-meteo", days: [], has_rain_warning: false,
  }));
  await page.route(`**/api/v1/trips/${tripId}/stops`, async (route) => {
    saveStopsCalls += 1;
    await fulfillApi(route, {});
  });

  await page.goto(`/trips/${tripId}`);
  await page.locator("button:has-text('edit')").click();
  await expectAllFormsUseNoValidate(page.locator("body"));
  await page.getByLabel("Giờ dự kiến").fill("99:99");
  await page.getByLabel("Thời lượng (phút)").fill("2");
  await page.getByRole("button", { name: "Áp dụng" }).click();
  await expect(page.getByText(/Giờ dự kiến phải theo định dạng HH:MM/)).toBeVisible();
  await expect(page.getByText(/Thời lượng phải lớn hơn hoặc bằng 5/)).toBeVisible();
  expect(saveStopsCalls).toBe(0);
});

test("finance forms validate limits, budget items, members, and group expenses", async ({ page, traveler }) => {
  void traveler;
  let financeMutations = 0;
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
    id: tripId,
    owner_user_id: tripId,
    title: "Finance Trip",
    start_date: "2026-12-12",
    end_date: "2026-12-13",
    transport_mode: "CAR",
    stops: [],
    route_segments: [],
    total_distance_km: 0,
    total_duration_minutes: 0,
  }));
  const financeUrl = `**/api/v1/finance/trips/${tripId}`;
  await page.route(`${financeUrl}/members`, async (route) => {
    if (route.request().method() !== "GET") financeMutations += 1;
    await fulfillApi(route, { items: [] });
  });
  await page.route(`${financeUrl}/settlements`, (route) => fulfillApi(route, {
    member_balances: [], settlements: [], zero_sum_balance_vnd: 0,
  }));
  await page.route(`${financeUrl}/budgets`, async (route) => {
    if (route.request().method() !== "GET") financeMutations += 1;
    await fulfillApi(route, {
      currency: "VND", total_limit_vnd: 0, total_spent_vnd: 0, total_remaining_vnd: 0,
      overall_utilization_pct: 0, overall_alert_status: "OK", categories: [],
    });
  });
  await page.route(`${financeUrl}/budget-items`, async (route) => {
    financeMutations += 1;
    await fulfillApi(route, {});
  });
  await page.route(`${financeUrl}/group-expenses`, async (route) => {
    financeMutations += 1;
    await fulfillApi(route, {});
  });

  await page.goto(`/trips/${tripId}`);
  await page.getByRole("button", { name: "Ngân sách và chia tiền" }).click();
  await expectAllFormsUseNoValidate(page.locator("body"));

  await page.getByLabel("Hạn mức Ăn uống").fill("-100");
  await page.getByRole("button", { name: "Lưu hạn mức" }).click();
  await expect(page.getByText(/Hạn mức ăn uống phải là số nguyên không âm/)).toBeVisible();

  await page.getByRole("button", { name: "Ghi chi tiêu" }).click();
  await expect(page.getByText("Vui lòng nhập tên khoản chi.")).toBeVisible();
  await expect(page.getByText("Vui lòng nhập số tiền chi tiêu.")).toBeVisible();

  await page.getByLabel("Số tiền khoản chi (VND)").fill("abc");
  await page.getByRole("button", { name: "Ghi chi tiêu" }).click();
  await expect(page.getByText(/Số tiền chi tiêu phải là số nguyên dương/)).toBeVisible();

  await page.getByRole("button", { name: "Thêm", exact: true }).click();
  await expect(page.getByText("Vui lòng nhập tên thành viên.")).toBeVisible();

  await page.getByRole("button", { name: "Chia đều chi phí" }).click();
  await expect(page.getByText("Vui lòng thêm ít nhất 1 thành viên trước khi chia tiền.")).toBeVisible();
  await expect(page.getByText("Vui lòng nhập nội dung chi.")).toBeVisible();
  await expect(page.getByText("Vui lòng nhập số tiền chia nhóm.")).toBeVisible();
  expect(financeMutations).toBe(0);
});

test("explore feedback, planner, and Q&A forms validate without HTML5 tooltips", async ({ page, traveler }) => {
  void traveler;
  let mutations = 0;
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/affiliate/links?**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, {
    total: 1,
    items: [{
      destination_id: tripId, canonical_name: "Chùa Biển", latitude: 16.05,
      longitude: 108.2, category: "CULTURE", province_code: "48",
      primary_source: "TEST", verification_status: "VERIFIED", data_quality_score: 90,
    }],
  }));
  await page.route(`**/api/v1/destinations/${tripId}/feedback`, async (route) => {
    mutations += 1;
    await fulfillApi(route, {});
  });
  await page.route("**/api/v1/demo/agent/plan", async (route) => {
    mutations += 1;
    await fulfillApi(route, {});
  });
  await page.route("**/api/v1/ai/knowledge-query", async (route) => {
    mutations += 1;
    await fulfillApi(route, {});
  });

  await page.goto("/explore");
  await expectAllFormsUseNoValidate(page.locator("body"));

  await page.getByRole("button", { name: "Báo sai sót" }).click();
  await page.getByRole("button", { name: "Gửi phản hồi" }).click();
  await expect(page.getByText("Vui lòng nhập nội dung góp ý.")).toBeVisible();

  await page.getByRole("button", { name: "Lên lịch trình", exact: true }).click();
  await page.getByLabel("Yêu cầu lịch trình").fill("A");
  await page.getByRole("button", { name: "Gợi ý lịch trình" }).click();
  await expect(page.getByText("Yêu cầu lịch trình phải có ít nhất 2 ký tự.")).toBeVisible();

  await page.getByRole("button", { name: "Hỏi đáp du lịch", exact: true }).click();
  await page.getByLabel("Câu hỏi về điểm đến").fill("");
  await page.getByRole("button", { name: "Hỏi trợ lý" }).click();
  await expect(page.getByText("Vui lòng nhập câu hỏi.")).toBeVisible();
  expect(mutations).toBe(0);
});

test("guide studio and data portal forms validate UUIDs, times, and JSON", async ({ page }) => {
  let mutations = 0;
  await page.addInitScript(() => localStorage.setItem("tripmind_token", "admin-fixture-token"));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, {
    id: tripId, email: "admin@example.test", role: "DATA_ADMIN", display_name: "Admin",
  }));
  await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, {
    items: [{ id: tripId, unit_code: "48", name: "Đà Nẵng" }],
  }));
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, {
    items: [{ destination_id: tripId, canonical_name: "Ngũ Hành Sơn", category: "CULTURE", latitude: 16.0, longitude: 108.2, province_code: "48" }],
  }));
  await page.route("**/api/v1/guide/**", async (route) => {
    if (route.request().method() !== "GET") mutations += 1;
    await fulfillApi(route, { items: [], by_service_group: [] });
  });
  await page.route("**/api/v1/weather/forecast?**", (route) => fulfillApi(route, {
    status: "UNAVAILABLE", source: "open-meteo", date: "2026-12-25", slots: [], days: [], has_rain_warning: false,
  }));

  await page.goto("/guide/studio");
  await page.getByRole("button", { name: "Tạo Lịch trình thổ địa" }).click();
  await expectAllFormsUseNoValidate(page.locator("body"));

  await page.getByRole("button", { name: "Xuất bản" }).click();
  await expect(page.getByText("Vui lòng nhập tên lịch trình.")).toBeVisible();

  await page.getByLabel("ID Live Itinerary").fill("not-a-uuid");
  await page.getByLabel("Giờ hẹn đón").fill("25:99");
  await page.getByRole("button", { name: /Đổi Plan B/ }).click();
  await expect(page.getByText("ID Live Itinerary không đúng định dạng mã hợp lệ.")).toBeVisible();
  await expect(page.getByText(/Giờ hẹn đón phải theo định dạng HH:MM/)).toBeVisible();

  await page.getByLabel("Nội dung yêu cầu Micro-tour").fill("Hi");
  await page.getByRole("button", { name: /Gửi yêu cầu Micro-tour/ }).click();
  await expect(page.getByText("Nội dung yêu cầu phải có ít nhất 3 ký tự.")).toBeVisible();
  expect(mutations).toBe(0);

  await page.route("**/api/v1/analytics/coverage", (route) => fulfillApi(route, { provinces: [] }));
  await page.route("**/api/v1/pipeline-runs?*", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/quarantine?*", (route) => fulfillApi(route, {
    items: [{ quarantine_id: tripId, source_name: "OSM", failure_reason: "MISSING_COORDINATES" }],
  }));
  await page.route("**/api/v1/destinations/*/lineage", async (route) => {
    mutations += 1;
    await fulfillApi(route, {});
  });
  await page.route(`**/api/v1/quarantine/${tripId}/resolve`, async (route) => {
    mutations += 1;
    await fulfillApi(route, {});
  });

  await page.goto("/data-portal");
  await expectAllFormsUseNoValidate(page.locator("body"));

  await page.getByLabel("UUID điểm đến").fill("bad-uuid");
  await page.getByRole("button", { name: "Truy vết" }).click();
  await expect(page.getByText("UUID điểm đến không đúng định dạng mã hợp lệ.")).toBeVisible();

  await page.getByLabel("Dữ liệu đã xác minh (JSON)").fill("not-json");
  await page.getByRole("button", { name: "Duyệt & Replay" }).click();
  await expect(page.getByText("Dữ liệu đã xác minh (JSON) không phải JSON hợp lệ.").first()).toBeVisible();
  expect(mutations).toBe(0);
});
