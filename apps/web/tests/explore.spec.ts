import type { Page } from "@playwright/test";
import { expect, fulfillApi, test, tripId } from "./fixtures";

function destination(index: number) {
  return {
    destination_id: `00000000-0000-4000-8000-${String(index).padStart(12, "0")}`,
    canonical_name: `Địa điểm ${index}`,
    latitude: 16.06, longitude: 108.22, category: "FOOD", province_code: "48",
    primary_source: "OSM_OVERPASS_GEOFABRIK", verification_status: "UNVERIFIED",
    data_quality_score: 55, estimated_ticket_price_vnd: null,
  };
}

async function setupExplore(page: Page, total = 31) {
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, {
    id: tripId, role: "TRAVELER", display_name: "Traveler", email: "traveler@example.test",
  }));
  await page.route("**/api/v1/admin-units?**", (route) => fulfillApi(route, {
    items: [{ id: tripId, unit_code: "48", name: "Thành phố Đà Nẵng" },
      { id: tripId + "1", unit_code: "79", name: "Thành phố Hồ Chí Minh" }],
  }));
  await page.route("**/api/v1/destinations?**", (route) => {
    const query = new URL(route.request().url()).searchParams;
    const rows = query.get("admin_unit") === "79"
      ? [destination(32), destination(33)]
      : Array.from({ length: total }, (_, index) => destination(index + 1));
    const current = Number(query.get("page") || 1);
    const size = Number(query.get("page_size") || 30);
    return fulfillApi(route, { total: rows.length, items: rows.slice((current - 1) * size, current * size) });
  });
}

test("travelers can reach destinations beyond the first page and filters reset pagination", async ({ page }) => {
  await setupExplore(page);
  await page.goto("/explore");
  await expect(page.locator("article")).toHaveCount(30);
  await page.getByRole("button", { name: "Trang sau", exact: true }).click();
  await expect(page.locator("article")).toHaveCount(1);
  await expect(page.getByRole("heading", { level: 2, name: "Địa điểm 31", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Trang sau", exact: true })).toBeDisabled();
  await page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" }).selectOption("79");
  await expect(page.locator("article")).toHaveCount(2);
  await expect(page.getByRole("button", { name: "Địa điểm (2)", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Địa điểm 32", exact: true })).toBeVisible();
});

test("a full next page opens at the start of the results", async ({ page }) => {
  await setupExplore(page, 61);
  await page.goto("/explore");
  await expect(page.locator("article")).toHaveCount(30);
  await page.getByRole("button", { name: "Trang sau", exact: true }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Địa điểm 31", exact: true })).toBeInViewport();
  await expect(page.getByRole("region", { name: "Danh sách địa điểm", exact: true })).toBeFocused();
});

test("recovered unnamed places show an honest label and unknown price", async ({ page }) => {
  await setupExplore(page, 1);
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, {
    total: 1, items: [{ ...destination(1), canonical_name: "Quán cà phê chưa có tên – Xã Thu Bồn" }],
  }));
  await page.goto("/explore");
  const card = page.locator("article").first();
  await expect(card.getByRole("heading", { name: "Quán cà phê chưa có tên – Xã Thu Bồn" })).toBeVisible();
  await expect(card.getByText("Chưa rõ", { exact: true })).toBeVisible();
  await expect(card.getByText(/Miễn phí|0 ₫|OSM_OVERPASS_GEOFABRIK|UNVERIFIED/)).toHaveCount(0);
});

test("the home page describes destinations without implementation terminology", async ({ page }) => {
  await setupExplore(page);
  await page.goto("/");
  await expect(page.getByText(/31 địa điểm/)).toBeVisible();
  await expect(page.getByText(/POI|Gold|Golden Seed|Valhalla|DQ\s*[≥0-9]|Non-OTA/)).toHaveCount(0);
});

test("registration describes account choices without internal role or model names", async ({ page }) => {
  await page.goto("/register");
  await expect(page.getByText("Du khách", { exact: true })).toBeVisible();
  await expect(page.getByText(/RAG|TRAVELER|TOUR_GUIDE|Guide Studio/)).toHaveCount(0);
});

test("traveler screens hide technical provenance in cards, planning, answers and feedback", async ({ page, traveler }) => {
  void traveler;
  await setupExplore(page);
  await page.route("**/api/v1/demo/agent/plan", (route) => fulfillApi(route, {
    status: "SUCCESS", transport_mode: "CAR", stops: [destination(1)], route_segments: [],
    tool_loops_used: 4, grounded_100_pct: true,
  }));
  await page.route("**/api/v1/ai/knowledge-query", (route) => fulfillApi(route, {
    answer: "Bạn có thể ghé Địa điểm 1.", grounded: true, out_of_scope: false,
    citations: [{ destination_id: destination(1).destination_id, canonical_name: "Địa điểm 1",
      province_code: "48", source_name: "OSM_OVERPASS_GEOFABRIK", similarity: 0.9 }],
    latency_ms: 12, cached: true,
  }));
  await page.goto("/explore");
  await expect(page.locator("article")).toHaveCount(30);
  const jargon = /OSM_OVERPASS_GEOFABRIK|DQ\s*[≥0-9]|UNVERIFIED|Gold DB|POI|RAG|pgvector|HNSW|Kafka|Grounded|Loops:|Valhalla|0% Hallucination/;
  await expect(page.getByText(jargon)).toHaveCount(0);
  await page.locator("article").first().getByRole("button", { name: "Báo sai sót" }).click();
  await expect(page.getByRole("button", { name: "Gửi phản hồi", exact: true })).toBeVisible();
  await expect(page.getByText(jargon)).toHaveCount(0);
  await page.getByRole("button", { name: "Lên lịch trình", exact: true }).click();
  await page.getByRole("button", { name: "Gợi ý lịch trình", exact: true }).click();
  await expect(page.getByText("1 điểm dừng", { exact: true })).toBeVisible();
  await expect(page.getByText(jargon)).toHaveCount(0);
  await page.getByRole("button", { name: "Hỏi đáp du lịch", exact: true }).click();
  await page.getByRole("button", { name: "Hỏi trợ lý", exact: true }).click();
  await expect(page.getByText("Bạn có thể ghé Địa điểm 1.", { exact: true })).toBeVisible();
  await expect(page.getByText(jargon)).toHaveCount(0);
});

test("enriched descriptions and weekly hours use plain traveler language", async ({ page }) => {
  await setupExplore(page, 1);
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, {
    total: 1, items: [{ ...destination(1),
      description: "Bảo tàng tại Phường Hải Châu, Đà Nẵng.",
      opening_hours_json: { raw: "Mo-Fr 08:00-17:00; Sa-Su off", timezone: "Asia/Ho_Chi_Minh", rules: [
        { days: ["Mo", "Tu", "We", "Th", "Fr"], state: "open", intervals: [{ start: "08:00", end: "17:00", ends_next_day: false }] },
        { days: ["Sa", "Su"], state: "closed", intervals: [] },
      ] },
      tripmind_enrichment: { source_name: "WIKIDATA_WIKIPEDIA", comparison: "MATCHED" },
    }],
  }));
  await page.goto("/explore");
  const card = page.locator("article").first();
  await expect(card.getByText("Bảo tàng tại Phường Hải Châu, Đà Nẵng.", { exact: true })).toBeVisible();
  await expect(card.getByText(/Thứ Hai–Thứ Sáu: 08:00–17:00/)).toBeVisible();
  await expect(card.getByText(/Thứ Bảy–Chủ nhật: Đóng cửa/)).toBeVisible();
  await expect(card.getByText(/Mo-Fr|Sa-Su|WIKIDATA|OSM_|MATCHED|Bronze|Silver|Gold/)).toHaveCount(0);
});

test("unsupported opening hours remain unknown instead of showing technical expressions", async ({ page }) => {
  await setupExplore(page, 1);
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, {
    total: 1, items: [{ ...destination(1), opening_hours_json: { raw: "sunrise-sunset; PH off" } }],
  }));
  await page.goto("/explore");
  const card = page.locator("article").first();
  await expect(card.getByText("Giờ mở cửa: Chưa có dữ liệu xác minh", { exact: true })).toBeVisible();
  await expect(card.getByText(/sunrise|sunset|PH off|Miễn phí/)).toHaveCount(0);
});

test("a legacy province name filters by the resolved administrative unit rather than POI text", async ({ page }) => {
  await setupExplore(page, 1);
  const province = { id: tripId, unit_code: "48", name: "Thành phố Đà Nẵng",
    legacy_aliases: [{ alias_name: "Quảng Nam", alias_type: "LEGACY_NAME" }] };
  const lookups: string[] = [];
  await page.route("**/api/v1/admin-units?**", (route) => {
    const query = new URL(route.request().url()).searchParams;
    if (query.has("q")) lookups.push(query.get("q")!);
    return fulfillApi(route, { items: query.get("q") === "Tam Kỳ" ? [] : [province] });
  });
  await page.route("**/api/v1/destinations?**", (route) => {
    const query = new URL(route.request().url()).searchParams;
    const inProvince = query.get("admin_unit") === "48" && !query.has("q");
    const namedPoi = query.get("q") === "Tam Kỳ" && query.get("admin_unit") === "48";
    return fulfillApi(route, { total: 1, items: [{ ...destination(1),
      canonical_name: inProvince ? "Di sản Hội An" : namedPoi ? "Bảo tàng Tam Kỳ" : "Ngoài bộ lọc",
      estimated_ticket_price_vnd: inProvince ? 0 : null,
    }] });
  });
  await page.goto("/explore");
  const search = page.getByRole("textbox", { name: "Tìm địa điểm hoặc tên khu vực" });
  await search.fill("quang nam");
  await search.press("Enter");
  await expect(page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" })).toHaveValue("48");
  const card = page.getByRole("article").first();
  await expect(card.getByRole("heading", { name: "Di sản Hội An" })).toBeVisible();
  await expect(card.getByText("Miễn phí", { exact: true })).toBeVisible();
  await expect(page.getByTitle("Di sản Hội An", { exact: true })).toBeVisible();
  await search.fill("Tam Kỳ");
  await search.press("Enter");
  await expect(card.getByRole("heading", { name: "Bảo tàng Tam Kỳ" })).toBeVisible();
  await expect(card.getByText("Chưa rõ", { exact: true })).toBeVisible();
  expect(lookups).toEqual(["quang nam", "Tam Kỳ"]);
});
