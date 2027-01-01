import { expect, fulfillApi, test } from "./fixtures";

test("guide changes the selected live stop and meeting while a guest sees the update without reloading", async ({ browser, page }) => {
  const id = "30000000-0000-4000-8000-000000000001";
  const replacementId = "30000000-0000-4000-8000-000000000002";
  const initialStops = [
    { destination_id: id, canonical_name: "Cầu Rồng" },
    { destination_id: "30000000-0000-4000-8000-000000000003", canonical_name: "Biển Mỹ Khê" },
  ];
  let live = { id, version: 1, title: "Đà Nẵng trực tiếp", active_stops_json: initialStops,
    pickup_pin_lat: null as number | null, pickup_pin_lng: null as number | null, pickup_pin_label: "",
    meeting_time_text: "", checklist_json: [] as { label: string; done: boolean }[], meeting_reminder_text: "" };
  await page.addInitScript(() => localStorage.setItem("tripmind_token", "guide-fixture"));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, { id, role: "TOUR_GUIDE", display_name: "Linh" }));
  await page.route("**/api/v1/guide/**", (route) => fulfillApi(route, { items: [], by_service_group: [] }));
  await page.route("**/api/v1/weather/forecast?**", (route) => fulfillApi(route, { slots: [] }));
  await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [{
    destination_id: replacementId, canonical_name: "Bảo tàng Chăm", province_code: "48",
    category: "CULTURE", latitude: 16.06, longitude: 108.22,
  }] }));
  await page.route("**/api/v1/guide/live-itineraries", (route) => fulfillApi(route, { items: [{ id, title: live.title }] }));
  await page.route(`**/api/v1/guide/live-itineraries/${id}`, (route) => fulfillApi(route, live));
  await page.route(`**/api/v1/guide/live-itineraries/${id}/plan-b`, (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      stop_index: 1, expected_version: 1, plan_b_destination_id: replacementId,
      pickup_pin_lat: 16.061, pickup_pin_lng: 108.221, pickup_pin_label: "Sảnh chính", meeting_time_text: "14:30",
    });
    live = { ...live, version: 2, pickup_pin_label: "Sảnh chính", pickup_pin_lat: 16.061, pickup_pin_lng: 108.221,
      meeting_time_text: "14:30", active_stops_json: [initialStops[0], { destination_id: replacementId, canonical_name: "Bảo tàng Chăm" }] };
    return fulfillApi(route, live);
  });
  await page.route(`**/api/v1/guide/live-itineraries/${id}/live-state`, (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      expected_version: 2, checklist: [{ label: "Mang vé", done: false }], meeting_reminder_text: "Đến sớm 10 phút",
    });
    live = { ...live, version: 3, checklist_json: [{ label: "Mang vé", done: false }], meeting_reminder_text: "Đến sớm 10 phút" };
    return fulfillApi(route, live);
  });
  const guest = await browser.newPage();
  try {
    await guest.route("**/api/v1/demo/shared-trips/**", (route) => route.fulfill({ status: 404, json: {} }));
    await guest.route("**/api/v1/shared/*/weather", (route) => route.fulfill({ status: 404, json: {} }));
    await guest.route("**/api/v1/affiliate/links?**", (route) => fulfillApi(route, { items: [] }));
    await guest.route("**/api/v1/guide/live-shared/*", (route) => {
      expect(route.request().headers().authorization).toBeUndefined();
      const since = new URL(route.request().url()).searchParams.get("since_version");
      return since === String(live.version) ? route.fulfill({ status: 304 }) : fulfillApi(route, live);
    });
    await guest.goto("/shared/fixture-live");
    await expect(guest.getByRole("heading", { name: "Biển Mỹ Khê" })).toBeVisible();
    await page.goto("/guide/studio");
    await page.getByLabel("Lịch trình đang chia sẻ").selectOption(id);
    await page.getByLabel("Điểm dừng cần thay").selectOption("1");
    await page.getByLabel("Điểm thay thế").selectOption(replacementId);
    await page.getByLabel("Vĩ độ điểm đón").fill("16.061");
    await page.getByLabel("Kinh độ điểm đón").fill("108.221");
    await page.getByLabel("Tên điểm đón").fill("Sảnh chính");
    await page.getByLabel("Giờ hẹn đón").fill("14:30");
    await page.getByRole("button", { name: /Đổi điểm và báo khách/ }).click();
    await expect(guest.getByRole("heading", { name: "Bảo tàng Chăm" })).toBeVisible();
    await expect(guest.getByText(/Sảnh chính.*14:30/)).toBeVisible();
    await page.getByLabel("Danh sách chuẩn bị").fill("Mang vé");
    await page.getByLabel("Nhắc lịch hẹn").fill("Đến sớm 10 phút");
    await page.getByRole("button", { name: "Lưu điểm hẹn và danh sách chuẩn bị" }).click();
    await expect(guest.getByText("Mang vé", { exact: true })).toBeVisible();
    await expect(guest.getByText("Đến sớm 10 phút", { exact: true })).toBeVisible();
  } finally {
    await guest.close();
  }
});

test("signed-in clone and share clicks keep signed itinerary context and the bearer actor", async ({ page, traveler }) => {
  const itineraryId = "30000000-0000-4000-8000-000000000010";
  const destinationId = "30000000-0000-4000-8000-000000000011";
  const partnerId = "30000000-0000-4000-8000-000000000012";
  const templateId = "30000000-0000-4000-8000-000000000013";
  const live = {
    id: itineraryId, title: "Đà Nẵng", version: 1,
    active_stops_json: [{ destination_id: destinationId, canonical_name: "Cầu Rồng" }],
  };
  const shareUrl = "/shared/fixture-clone";
  await page.route("**/api/v1/trips", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/guide/templates", (route) => fulfillApi(route, { items: [{
    id: templateId, creator_name: "Linh", title: live.title, province_code: "48", clone_count: 0, stops_json: [],
  }] }));
  await page.route(`**/api/v1/guide/templates/${templateId}/clone`, (route) => fulfillApi(route, {
    ...live, share_url: shareUrl, share_token: "fixture-clone",
  }));
  await page.route("**/api/v1/demo/shared-trips/**", (route) => route.fulfill({ status: 404, json: {} }));
  await page.route("**/api/v1/shared/*/weather", (route) => route.fulfill({ status: 404, json: {} }));
  await page.route("**/api/v1/guide/live-shared/*", (route) => fulfillApi(route, live));
  await page.route("**/api/v1/affiliate/links?**", (route) => {
    const query = new URL(route.request().url()).searchParams;
    expect(query.get("itinerary_id")).toBe(itineraryId);
    expect(query.get("destination_id")).toBe(destinationId);
    return fulfillApi(route, { items: [{
      partner_id: partnerId, partner_name: "Đối tác thử nghiệm", service_group: "ACTIVITY",
      destination_id: destinationId, itinerary_id: itineraryId, context_token: "fixture-signed-context",
      disclosure_label: "Liên kết đối tác",
    }] });
  });
  const target = "https://partner.example.test/offer";
  await page.context().route(target, (route) => route.fulfill({ body: "Ưu đãi thử nghiệm", contentType: "text/plain" }));
  let clicks = 0;
  await page.route("**/api/v1/affiliate/redirect?**", (route) => {
    const query = new URL(route.request().url()).searchParams;
    expect(query.get("partner_id")).toBe(partnerId);
    expect(query.get("context_token")).toBe("fixture-signed-context");
    expect(query.get("creator_guide_id")).toBeNull();
    expect(route.request().headers().authorization).toBe("Bearer browser-fixture-token");
    clicks += 1;
    return fulfillApi(route, { url: target });
  });
  await page.goto("/trips");
  await page.getByRole("button", { name: "Nhân bản tuyến này" }).click();
  for (const source of ["clone", "share"]) {
    if (source === "share") await page.getByRole("link", { name: "Xem bản trực tiếp" }).click();
    const popupPromise = page.waitForEvent("popup");
    await page.getByRole("link", { name: /Liên kết đối tác.*Đối tác thử nghiệm/ }).click();
    const popup = await popupPromise;
    await popup.waitForURL(target);
    await popup.close();
  }
  expect(clicks).toBe(2);
});
