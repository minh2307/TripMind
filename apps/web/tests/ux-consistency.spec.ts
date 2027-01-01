import { expect, fulfillApi, test, tripId } from "./fixtures";

const province = {
  id: "u-48", unit_code: "48", name: "Thành phố Đà Nẵng", level_type: "PROVINCE_CITY",
  legacy_aliases: [{ alias_name: "Tỉnh Quảng Nam", alias_type: "LEGACY_NAME" }],
};

const beachProvince = { id: "u-56", unit_code: "56", name: "Tỉnh Khánh Hòa", level_type: "PROVINCE_CITY", legacy_aliases: [] };
const ward = {
  id: "u-03006", unit_code: "03006", name: "Phường Sa Pa", level_type: "COMMUNE_WARD_SPECIAL",
  legacy_aliases: [{ alias_name: "Phường Phan Si Păng", alias_type: "LEGACY_NAME" }],
};

const place = {
  destination_id: "10000000-0000-4000-8000-000000000001", canonical_name: "Quán Bé Mặn", category: "FOOD",
  latitude: 16.06, longitude: 108.22, province_code: "48", primary_source: "OSM",
  verification_status: "UNVERIFIED", data_quality_score: 70, estimated_ticket_price_vnd: 0,
};

test.describe("home", () => {
  let searches: URLSearchParams[];

  test.beforeEach(async ({ page }) => {
    searches = [];
    // Mirror the real contract: unsupported level_type is rejected, unknown query keys are ignored.
    await page.route("**/api/v1/admin-units?**", (route) => {
      const query = new URL(route.request().url()).searchParams;
      // Like the API, a name lookup matches substrings: "Vinh" also returns units that only contain it.
      if (query.has("q")) return fulfillApi(route, { items: [{ ...beachProvince, name: "Tỉnh Vĩnh Long" }, ward] });
      return query.get("level_type") === "PROVINCE_CITY"
        ? fulfillApi(route, { items: [province, beachProvince] })
        : route.fulfill({ status: 422, json: { detail: "invalid level_type" } });
    });
    await page.route("**/api/v1/destinations?**", (route) => {
      const query = new URL(route.request().url()).searchParams;
      if (query.get("page_size") === "3" || query.get("page_size") === "50") searches.push(query);
      // Like the API, "phở" also finds "Phòng": the match ignores accents and word boundaries.
      const items = query.get("q") === "phở" ? [{ ...place, canonical_name: "Phòng trưng bày" }] : query.has("q") ? [] : [place];
      return fulfillApi(route, { items, total: items.length });
    });
    await page.goto("/");
    await expect(page.getByLabel("Chọn tỉnh thành").locator("option")).toHaveText(["Toàn quốc", "Thành phố Đà Nẵng", "Tỉnh Khánh Hòa"]);
  });

  async function ask(page: import("@playwright/test").Page, question: string) {
    await page.getByLabel("Đặt câu hỏi du lịch cho TripMind AI").fill(question);
    await page.getByRole("button", { name: "Gửi yêu cầu" }).click();
  }

  test("a signed-out question filters by the place and topic it names", async ({ page }) => {
    await ask(page, "3 ngày ở Đà Nẵng ăn gì?");
    await expect(page.getByRole("heading", { name: "Quán Bé Mặn" })).toBeVisible();
    expect(Object.fromEntries(searches[0])).toEqual({ admin_unit: "48", category: "FOOD", page_size: "3" });
    await expect(page.getByText("Giá vé tham khảo: Miễn phí")).toBeVisible();
    await expect(page.getByRole("link", { name: "Xem trên bản đồ" })).toHaveAttribute("href", `/explore?poi=${place.destination_id}`);
  });

  test("a former province name and the chosen province both resolve to the current unit", async ({ page }) => {
    await ask(page, "bao tang o quang nam");
    await expect.poll(() => searches.length).toBe(2);
    expect(Object.fromEntries(searches[0])).toEqual({ admin_unit: "48", category: "CULTURE", q: "bảo tàng", page_size: "50" });
    expect(Object.fromEntries(searches[1])).toEqual({ admin_unit: "48", category: "CULTURE", page_size: "3" });
    await page.getByLabel("Chọn tỉnh thành").selectOption("48");
    await ask(page, "Bà Nà");
    await expect.poll(() => searches.length).toBe(4);
    expect(Object.fromEntries(searches[3])).toEqual({ q: "Bà Nà", admin_unit: "48", page_size: "50" });
  });

  test("an unknown question says nothing was found instead of listing unrelated places", async ({ page }) => {
    await ask(page, "Khách sạn gần biển");
    await expect(page.getByText(/Chưa tìm thấy điểm đến/)).toBeVisible();
    expect(searches[0].get("q")).toBe("Khách sạn gần biển");
    await expect(page.getByRole("heading", { name: "Quán Bé Mặn" })).toHaveCount(0);
  });

  test("a place that is not a province still limits the search", async ({ page }) => {
    await ask(page, "Leo núi ở Sa Pa");
    await expect.poll(() => searches.length).toBe(1);
    expect(Object.fromEntries(searches[0])).toEqual({ admin_unit: "03006", category: "MOUNTAIN", page_size: "3" });
    await expect(page.getByText("Gợi ý 1 địa điểm núi tại Phường Sa Pa:")).toBeVisible();
    await ask(page, "leo nui o sa pa");
    await expect.poll(() => searches.length).toBe(2);
    expect(searches[1].get("admin_unit")).toBe("03006");
    await ask(page, "Bãi biển ở đâu đẹp");
    await expect.poll(() => searches.length).toBe(3);
    expect(Object.fromEntries(searches[2])).toEqual({ category: "BEACH", page_size: "3" });
  });

  test("a question that names a place only ever searches for that name", async ({ page }) => {
    for (const [question, ...expected] of [
      ["Núi Bà Đen", { q: "Núi Bà Đen" }],
      ["Wayne's Coffee", { q: "Wayne's Coffee" }],
      ["Dinh Độc Lập mở cửa mấy giờ?", { q: "Dinh Độc Lập mở cửa mấy giờ" }, { q: "Dinh Độc Lập" }],
      ["Chợ đêm Đà Nẵng", { q: "Chợ đêm Đà Nẵng" }, { admin_unit: "48", q: "Chợ đêm" }, { admin_unit: "48", q: "Chợ đêm Đà Nẵng" }],
      ["phở ở Thành phố Đà Nẵng", { q: "phở ở Thành phố Đà Nẵng" }, { admin_unit: "48", q: "phở" }],
    ] as const) {
      const before = searches.length;
      await ask(page, question);
      await expect(page.getByText(`Chưa tìm thấy điểm đến phù hợp với "${question}"`)).toBeVisible();
      const sent = searches.slice(before).map((query) => Object.fromEntries(query));
      expect(sent).toEqual(expected.map((query) => ({ ...query, page_size: "50" })));
    }
  });

  test("a big town is searched before the province it was merged into", async ({ page }) => {
    const merged = { ...province, id: "u-79", unit_code: "79", name: "Thành phố Hồ Chí Minh",
      legacy_aliases: ["Vũng Tàu", "TP.HCM"].map((alias_name) => ({ alias_name, alias_type: "LEGACY_PROVINCE" })) };
    const town = { ...ward, id: "u-26506", unit_code: "26506", name: "Phường Vũng Tàu", parent_id: "u-79", legacy_aliases: [] };
    await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, {
      items: new URL(route.request().url()).searchParams.has("q") ? [merged, town] : [merged],
    }));
    await page.reload();
    await expect(page.getByLabel("Chọn tỉnh thành").locator("option")).toHaveCount(2);
    searches.length = 0;
    await ask(page, "Ăn gì ở Vũng Tàu");
    await expect(page.getByText("Gợi ý 1 địa điểm ẩm thực tại Phường Vũng Tàu:")).toBeVisible();
    expect(searches.map((query) => query.get("admin_unit"))).toEqual(["26506"]);
    await ask(page, "ăn gì ở tphcm");
    await expect(page.getByText("Gợi ý 1 địa điểm ẩm thực tại Thành phố Hồ Chí Minh:")).toBeVisible();
  });

  test("an area TripMind does not know is not replaced by another one", async ({ page }) => {
    for (const question of ["Ăn gì ở Quận 1", "Quán ăn ở Vinh"]) {
      await ask(page, question);
      await expect(page.getByText(`Chưa tìm thấy điểm đến phù hợp với "${question}"`)).toBeVisible();
    }
    // Only the full sentence may be looked up as a name; no area or topic is guessed.
    expect(searches.map((query) => Object.fromEntries(query))).toEqual([{ q: "Quán ăn ở Vinh", page_size: "50" }]);
  });

  test("the chosen province helps a general question but never overrides a named one", async ({ page }) => {
    await page.getByLabel("Chọn tỉnh thành").selectOption("48");
    await ask(page, "Địa điểm nổi tiếng");
    await expect.poll(() => searches.length).toBe(1);
    expect(Object.fromEntries(searches[0])).toEqual({ admin_unit: "48", page_size: "3" });
    await ask(page, "Bãi biển ở Tỉnh Khánh Hòa");
    await expect.poll(() => searches.length).toBe(2);
    expect(Object.fromEntries(searches[1])).toEqual({ admin_unit: "56", category: "BEACH", page_size: "3" });
  });

  test("a new conversation cannot start while an answer is loading", async ({ page }) => {
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route("**/api/v1/destinations?page_size=3**", async (route) => { await held; await fulfillApi(route, { items: [place] }); });
    await ask(page, "Ăn gì ở Đà Nẵng");
    await expect(page.getByRole("button", { name: /Cuộc trò chuyện mới/ })).toBeDisabled();
    release();
    await expect(page.getByRole("button", { name: /Cuộc trò chuyện mới/ })).toBeEnabled();
  });

  test("a signed-in question the AI cannot answer still gets matching places", async ({ page, traveler }) => {
    void traveler;
    await page.evaluate(() => localStorage.setItem("tripmind_token", "browser-fixture-token"));
    await page.route("**/api/v1/ai/knowledge-query", (route) => fulfillApi(route, {
      answer: "Chưa có thông tin xác minh cho câu hỏi này.", grounded: false, refused_out_of_scope: true, citations: [],
    }));
    await ask(page, "Ăn gì ở Đà Nẵng?");
    await expect(page.getByRole("heading", { name: "Quán Bé Mặn" })).toBeVisible();
    await expect(page.getByText(/chưa có câu trả lời đã xác minh/i)).toBeVisible();
    await expect(page.getByText(/Đăng nhập để nhận/)).toHaveCount(0);
    await ask(page, "Viết code giúp tôi");
    await expect(page.getByText("Chưa có thông tin xác minh cho câu hỏi này.")).toBeVisible();
  });

  test("the sample answer is labelled and gives way to real answers", async ({ page }) => {
    await expect(page.getByText("Ví dụ minh họa", { exact: true })).toBeVisible();
    await expect(page.getByText(/Đã kiểm chứng từ|1\.2s|@linh\.local|Phản hồi trong/)).toHaveCount(0);
    await ask(page, "ăn gì ở Đà Nẵng");
    await expect(page.getByRole("heading", { name: "Quán Bé Mặn" })).toBeVisible();
    await expect(page.getByTestId("showcase-itinerary")).toHaveCount(0);
    await page.getByRole("button", { name: /Cuộc trò chuyện mới/ }).click();
    await expect(page.getByTestId("showcase-itinerary")).toBeVisible();
  });
});

test("header and footer only offer working controls, including sign-in on a phone", async ({ page }) => {
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [] }));
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/");
  const header = page.getByRole("banner");
  await expect(header.getByRole("link", { name: "Đăng nhập", exact: true })).toBeVisible();
  await expect(header.getByRole("link", { name: "Đăng ký", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Ngôn ngữ/ })).toHaveCount(0);
  await expect(page.getByRole("contentinfo").getByRole("link", { name: /Điều khoản|Bảo mật/ })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  const send = await page.getByRole("button", { name: "Gửi yêu cầu" }).boundingBox();
  expect(send!.x + send!.width).toBeLessThanOrEqual(360);
});

test("trip editor groups stops by day and moves a stop to another day", async ({ page, traveler }) => {
  void traveler;
  const stops = ["Cầu Rồng", "Chợ Hàn", "Ngũ Hành Sơn"].map((canonical_name, index) => ({
    ...place, destination_id: `10000000-0000-4000-8000-00000000000${index}`, canonical_name,
    day_number: index < 2 ? 1 : 2, stop_order: index + 1, planned_time: "09:00", duration_minutes: 60,
  }));
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [place] }));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
    id: tripId, owner_user_id: tripId, title: "Đà Nẵng", start_date: "2027-01-09", end_date: "2027-01-10",
    transport_mode: "CAR", stops, route_segments: [], total_distance_km: 8, total_duration_minutes: 15, routing_status: "OK",
  }));
  let saved: { canonical?: string; destination_id: string; day_number: number; stop_order: number }[] = [];
  await page.route(`**/api/v1/trips/${tripId}/stops`, (route) => {
    saved = route.request().postDataJSON().stops;
    return fulfillApi(route, {
      stops: saved.map((row) => ({ ...stops.find((stop) => stop.destination_id === row.destination_id), ...row })),
      route_segments: [], total_distance_km: 8, total_duration_minutes: 15, routing_status: "OK",
    });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/trips/${tripId}`);
  await expect(page.getByText(/^09\/01\/2027 → 10\/01\/2027/)).toBeVisible();
  await expect(page.getByRole("heading", { name: /^Ngày \d/ })).toHaveText(["Ngày 1 · 09/01/2027", "Ngày 2 · 10/01/2027"]);
  const itinerary = await page.getByRole("heading", { name: "Ngày 1 · 09/01/2027" }).boundingBox();
  const suggestions = await page.getByRole("heading", { name: "Gợi ý điểm đến" }).boundingBox();
  expect(itinerary!.y).toBeLessThan(suggestions!.y);

  await page.getByRole("button", { name: "Sửa Cầu Rồng" }).click();
  await page.getByLabel("Ngày trong chuyến đi").selectOption("2");
  await page.getByRole("button", { name: "Áp dụng" }).click();
  await page.getByRole("button", { name: "Lưu lộ trình" }).click();
  await expect(page.getByText("Đã lưu thứ tự điểm dừng.")).toBeVisible();
  expect(saved.map(({ destination_id, day_number, stop_order }) => [destination_id.slice(-1), day_number, stop_order]))
    .toEqual([["1", 1, 1], ["2", 2, 2], ["0", 2, 3]]);
});

test("a shared trip reads in plain language", async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/shared/*/weather", (route) => route.fulfill({ status: 404, json: {} }));
  await page.route("**/api/v1/demo/shared-trips/**", (route) => fulfillApi(route, {
    title: "Cuối tuần", start_date: "2027-01-09", end_date: "2027-01-10", transport_mode: "CAR",
    itinerary: { stops: [{ ...place, planned_time: "09:00", day_number: 1 }], route_segments: [] },
  }));
  await page.goto("/shared/plain-fixture");
  await expect(page.getByRole("heading", { name: "Quán Bé Mặn" })).toBeVisible();
  await expect(page.getByText("09/01/2027 → 10/01/2027 • Ô tô")).toBeVisible();
  await expect(page.getByText(/DQ|\/100|FOOD|Stop \d|Read-Only|Tỉnh 48/)).toHaveCount(0);
});

test("studio sidebar moves to the chosen section", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tripmind_token", "guide-fixture"));
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [], slots: [], by_service_group: [] }));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, { id: tripId, role: "TOUR_GUIDE", display_name: "Linh" }));
  await page.setViewportSize({ width: 1280, height: 500 });
  await page.goto("/guide/studio");
  await page.getByRole("button", { name: "Yêu cầu từ khách" }).click();
  await expect(page.getByRole("heading", { name: "Yêu cầu từ du khách" })).toBeInViewport();
});

test("the header search filters Explore, including a second search from there", async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [] }));
  const searches: (string | null)[] = [];
  await page.route("**/api/v1/destinations?**", (route) => {
    searches.push(new URL(route.request().url()).searchParams.get("q"));
    return fulfillApi(route, { items: [place], total: 1 });
  });
  await page.goto("/trips");
  const header = page.getByRole("banner").getByRole("textbox");
  await header.fill("Chợ Hàn");
  await header.press("Enter");
  await expect(page).toHaveURL(/\/explore\?q=/);
  const box = page.getByRole("textbox", { name: "Tìm địa điểm hoặc tên khu vực" });
  await expect(box).toHaveValue("Chợ Hàn");
  await expect.poll(() => searches.at(-1)).toBe("Chợ Hàn");
  await header.fill("Bà Nà");
  await header.press("Enter");
  await expect(box).toHaveValue("Bà Nà");
  await expect.poll(() => searches.at(-1)).toBe("Bà Nà");
});

test("a header search does not keep the area or the spinner of the previous one", async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [] }));
  let held: Promise<void> | undefined;
  await page.route("**/api/v1/admin-units?**", async (route) => {
    if (new URL(route.request().url()).searchParams.has("q")) await held;
    await fulfillApi(route, { items: [{ ...province, legacy_aliases: [{ alias_name: "Đà Nẵng", alias_type: "LEGACY_NAME" }] }] });
  });
  const searches: URLSearchParams[] = [];
  await page.route("**/api/v1/destinations?**", (route) => {
    searches.push(new URL(route.request().url()).searchParams);
    return fulfillApi(route, { items: [place], total: 1 });
  });
  await page.goto("/explore");
  const header = page.getByRole("banner").getByRole("textbox");
  const search = async (text: string) => { await header.fill(text); await header.press("Enter"); };
  await search("Đà Nẵng");
  await expect.poll(() => searches.at(-1)?.get("admin_unit")).toBe("48");
  await search("Hồ Hoàn Kiếm");
  await expect.poll(() => searches.at(-1)?.get("q")).toBe("Hồ Hoàn Kiếm");
  expect(searches.at(-1)?.has("admin_unit")).toBe(false);

  // Repeating the header search after one from the page's own form runs it again.
  const box = page.getByRole("textbox", { name: "Tìm địa điểm hoặc tên khu vực" });
  await box.fill("Chợ Bến Thành");
  await box.press("Enter");
  await expect.poll(() => searches.at(-1)?.get("q")).toBe("Chợ Bến Thành");
  await page.getByRole("button", { name: "Biển", exact: true }).click();
  await expect.poll(() => searches.at(-1)?.get("category")).toBe("BEACH");
  await page.getByRole("button", { name: /Lên lịch trình/ }).click();
  await search("Hồ Hoàn Kiếm");
  await expect.poll(() => searches.at(-1)?.get("q")).toBe("Hồ Hoàn Kiếm");
  await expect.poll(() => searches.at(-1)?.has("category")).toBe(false);
  await expect(page.getByRole("article")).toHaveCount(1);

  let release = () => {};
  held = new Promise<void>((resolve) => { release = resolve; });
  await search("Hội An");
  await expect(page.getByRole("button", { name: "Đang tìm…" })).toBeDisabled();
  await search("a".repeat(130));
  await expect(page.getByText(/từ khóa tìm kiếm.*120/i)).toBeVisible();
  release();
  await expect(page.getByRole("button", { name: "Đang tìm…" })).toHaveCount(0);
});

test.describe("in Vietnam, when UTC is still on the previous day", () => {
  test.use({ timezoneId: "Asia/Ho_Chi_Minh" });

  test("a new trip starts today and the guide link opens the guide section", async ({ page, traveler }) => {
    void traveler;
    await page.clock.setFixedTime(new Date("2027-03-05T18:30:00Z"));
    await page.route("**/api/v1/guide/templates", (route) => fulfillApi(route, { items: [] }));
    await page.route("**/api/v1/trips", async (route) => {
      // Trips arrive after the browser has jumped to the hash and push the section down.
      await page.waitForTimeout(600);
      await fulfillApi(route, { items: Array.from({ length: 9 }, (_, index) => ({
      id: `1111111${index}-1111-4111-8111-111111111111`, title: `Chuyến ${index}`, start_date: "2027-01-09", end_date: "2027-01-10",
      transport_mode: "CAR", stop_count: 2, active_share_count: 0,
      })) });
    });
    await page.goto("/trips#guide-templates");
    await expect(page.getByRole("heading", { name: "Chuyến 8" })).toBeAttached();
    await expect.poll(() => page.locator("#guide-templates").evaluate((section) => Math.round(section.getBoundingClientRect().top)))
      .toBeLessThan(400);
    await page.getByRole("button", { name: /Tạo.*mới/ }).first().click();
    await expect(page.getByLabel("Ngày bắt đầu")).toHaveValue("2027-03-06");
    await expect(page.getByLabel("Ngày kết thúc")).toHaveValue("2027-03-08");
  });
});

test("the trip editor is usable on a phone", async ({ page, traveler }) => {
  void traveler;
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [] }));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
  const name = "Bảo tàng Nghệ thuật Điêu khắc Chăm Đà Nẵng";
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
    id: tripId, owner_user_id: tripId, title: "Đà Nẵng", start_date: "2027-01-09", end_date: "2027-01-10", transport_mode: "CAR",
    stops: [{ ...place, canonical_name: name, day_number: 1, stop_order: 1, planned_time: "09:00", duration_minutes: 60 }],
    route_segments: [], routing_status: "OK",
  }));
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto(`/trips/${tripId}`);
  const stop = await page.getByRole("heading", { name }).boundingBox();
  expect(stop!.width).toBeGreaterThan(200);
  const map = await page.locator(".maplibregl-map").boundingBox();
  expect(map!.height).toBeGreaterThan(300);
  await page.evaluate(() => window.scrollTo(0, 600));
  await expect(page.getByRole("button", { name: "Sửa thông tin chuyến đi" })).not.toBeInViewport();
});

test("the admin header fits common laptop widths", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tripmind_token", "admin-fixture"));
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, { id: tripId, role: "DATA_ADMIN", display_name: "TripMind Data Admin" }));
  for (const width of [1024, 1280, 1440, 1536]) {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/");
    const button = page.getByRole("banner").getByRole("button", { name: "Đăng xuất" });
    await expect(button).toBeVisible();
    const spill = await button.evaluate((item) =>
      item.getBoundingClientRect().right - item.parentElement!.parentElement!.getBoundingClientRect().right);
    expect(spill, `at ${width}px`).toBeLessThanOrEqual(0);
  }
});

test("finance lists what was spent and who paid", async ({ page, traveler }) => {
  void traveler;
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [] }));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
    id: tripId, owner_user_id: tripId, title: "Đà Nẵng", start_date: "2027-01-09", end_date: "2027-01-10",
    transport_mode: "CAR", stops: [], route_segments: [], routing_status: "OK",
  }));
  const finance = `**/api/v1/finance/trips/${tripId}`;
  await page.route(`${finance}/budgets`, (route) => fulfillApi(route, {
    total_limit_vnd: 0, total_spent_vnd: 600000, total_remaining_vnd: 0, overall_utilization_pct: 0, overall_alert_status: "OK",
    categories: [], items: [{ id: "i1", category: "TRANSPORT", title: "Đổ xăng", amount_vnd: 600000 }],
  }));
  await page.route(`${finance}/members`, (route) => fulfillApi(route, { items: [{ id: "m1", display_name: "An" }] }));
  await page.route(`${finance}/settlements`, (route) => fulfillApi(route, {
    zero_sum_balance_vnd: 0, member_balances: [], settlements: [],
    expenses: [{ id: "e1", payer_member_id: "m1", title: "Thuê xe", amount_vnd: 1500000 }],
  }));
  await page.goto(`/trips/${tripId}`);
  await page.getByRole("button", { name: "Ngân sách và chia tiền" }).click();
  await expect(page.getByRole("list", { name: "Khoản chi đã ghi" })).toHaveText(/Đổ xăng.*Di chuyển.*600\.000/);
  await expect(page.getByRole("list", { name: "Chi tiêu nhóm đã ghi" })).toHaveText(/Thuê xe.*An trả.*1\.500\.000/);
});

test("deleting a trip asks first and keeps the trip when declined", async ({ page, traveler }) => {
  void traveler;
  let deletes = 0;
  await page.route("**/api/v1/guide/templates", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/trips", (route) => fulfillApi(route, { items: [{
    id: tripId, title: "Đà Nẵng", start_date: "2027-01-09", end_date: "2027-01-10",
    transport_mode: "CAR", stop_count: 2, active_share_count: 1,
  }] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => { deletes += 1; return fulfillApi(route, {}); });
  await page.goto("/trips");
  await expect(page.getByText("2 điểm dừng • 1 liên kết chia sẻ")).toBeVisible();
  page.once("dialog", (dialog) => dialog.dismiss());
  await page.getByTitle("Xóa tuyến đi").click();
  await expect(page.getByRole("heading", { name: "Đà Nẵng", exact: true })).toBeVisible();
  expect(deletes).toBe(0);
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByTitle("Xóa tuyến đi").click();
  await expect(page.getByRole("heading", { name: "Đà Nẵng", exact: true })).toHaveCount(0);
  expect(deletes).toBe(1);
});

test("icon names never spill over controls while the icon font is unavailable", async ({ page }) => {
  await page.route("**/*.woff2", (route) => (route.request().url().includes("materialsymbols") ? route.abort() : route.continue()));
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [place], total: 1 }));
  await page.goto("/explore");
  await expect(page.getByRole("article")).toHaveCount(1);
  const widest = await page.locator(".material-symbols-outlined").evaluateAll((icons) =>
    Math.max(...icons.map((icon) => icon.getBoundingClientRect().width / parseFloat(getComputedStyle(icon).fontSize))));
  expect(widest).toBeLessThanOrEqual(1.05);
});

test("studio and Explore fit a phone with long real content", async ({ page }) => {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.addInitScript(() => localStorage.setItem("tripmind_token", "guide-fixture"));
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [], by_service_group: [] }));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, { id: tripId, role: "TOUR_GUIDE", display_name: "Linh" }));
  const longTitle = "Một ngày đi bộ quanh phố cổ Hội An và làng rau Trà Quế";
  await page.route("**/api/v1/guide/live-itineraries", (route) => fulfillApi(route, { items: [{ id: tripId, title: longTitle, version: 1 }] }));
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [{ ...place, canonical_name: longTitle }], total: 1 }));
  await page.route("**/api/v1/weather/forecast?**", (route) => fulfillApi(route, {
    status: "OK", source: "open-meteo", date: "2027-01-09", days: [], has_rain_warning: false,
    slots: Array.from({ length: 8 }, (_, hour) => ({
      time: `${10 + hour}:00`, temp_c: 24, precip_prob_pct: 3, condition_label: "Mưa phùn", icon: "rain", is_rain_warning: false,
    })),
  }));
  await page.setViewportSize({ width: 375, height: 812 });
  for (const [path, marker] of [["/guide/studio", "Yêu cầu từ du khách"], ["/explore", "Lưu để xem khi mất mạng"]]) {
    await page.goto(path);
    await expect(page.getByText(marker, { exact: true }).first()).toBeVisible();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
    if (path !== "/guide/studio") continue;
    await expect(page.getByText("Có thể mưa nhỏ")).toBeVisible();
    // The Studio wrapper clips, so the document width alone would hide content that is cut off.
    const cut = await page.locator("#studio-overview").evaluate((box) => box.scrollWidth - box.clientWidth);
    expect(cut).toBeLessThanOrEqual(0);
  }
});

test("the data portal does not present a failed report as zero", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tripmind_token", "admin-fixture"));
  await page.route("**/ready", (route) => fulfillApi(route, { status: "ready" }));
  await page.route("**/api/v1/**", (route) => route.fulfill({ status: 503, json: { detail: "Storage unavailable" } }));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, { id: tripId, role: "DATA_ADMIN", display_name: "Admin" }));
  await page.goto("/data-portal");
  await expect(page.getByText("Storage unavailable")).toBeVisible();
  await expect(page.getByText("Chưa tải được hàng đợi kiểm duyệt.")).toBeVisible();
  await expect(page.getByText("Chưa tải được lịch sử pipeline.")).toBeVisible();
  await expect(page.getByText(/^0 POIs$|^0 \/ 0 tỉnh$|^0\.0%$|^0 bản ghi$|hiện đang trống/)).toHaveCount(0);
});

test("a new stop starts when the previous one ends", async ({ page, traveler }) => {
  void traveler;
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [place] }));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
    id: tripId, owner_user_id: tripId, title: "Đà Nẵng", start_date: "2027-01-09", end_date: "2027-01-10",
    transport_mode: "CAR", stops: [], route_segments: [], routing_status: "OK",
  }));
  await page.goto(`/trips/${tripId}`);
  const add = page.getByRole("button", { name: "+ Thêm", exact: true });
  await add.click();
  await add.click();
  await expect(page.getByText("09:00 (60p)")).toHaveCount(1);
  await expect(page.getByText("10:00 (60p)")).toHaveCount(1);
});

test("a long review reason wraps on a phone", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tripmind_token", "admin-fixture"));
  await page.route("**/ready", (route) => fulfillApi(route, { status: "ready" }));
  await page.route("**/api/v1/**", (route) => route.fulfill({ status: 503, json: { detail: "Storage unavailable" } }));
  await page.route("**/api/v1/quarantine?**", (route) => fulfillApi(route, { total: 1, items: [{
    quarantine_id: place.destination_id, source_name: "OSM_OVERPASS_GEOFABRIK",
    failure_reason: "OUTSIDE_VIETNAM_BOUNDING_BOX", resolution_status: "OPEN",
  }] }));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, { id: tripId, role: "DATA_ADMIN", display_name: "Admin" }));
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/data-portal");
  await expect(page.getByText("OUTSIDE_VIETNAM_BOUNDING_BOX")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
});
