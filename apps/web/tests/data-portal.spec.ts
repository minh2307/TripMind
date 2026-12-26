import { readFile } from "node:fs/promises";
import { expect, fulfillApi, test, tripId } from "./fixtures";

test("portal shows a pinned scorecard, pages the review queue and downloads filtered binary data", async ({ page }) => {
  const releaseId = "a".repeat(64);
  await page.addInitScript(() => localStorage.setItem("tripmind_token", "data-admin-fixture"));
  await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, {
    id: tripId, role: "DATA_ADMIN", display_name: "Data Admin",
  }));
  const rows = Array.from({ length: 34 }, (_, index) => ({
    province_code: String(index + 1).padStart(2, "0"), province_name: `Tỉnh ${index + 1}`,
    total_pois: index === 0 ? 2 : 0, missing_hours: index === 0 ? 1 : 0, missing_price: index === 0 ? 2 : 0,
    pct_has_hours: index === 0 ? 50 : 0, pct_has_price: 0, pct_stale: 0, avg_dq_score: 80,
  }));
  let healthReady = false;
  await page.route("**/ready", (route) => healthReady
    ? fulfillApi(route, { status: "ready", dependencies: { postgres: true, redis: true, kafka: true, iceberg: true } })
    : route.fulfill({ status: 503, json: { detail: "Dependencies unavailable: iceberg" } }));
  await page.route("**/api/v1/pipeline-runs?**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/quarantine?**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    const offset = Number(params.get("offset") ?? 0);
    const limit = Number(params.get("limit") ?? 10);
    const items = Array.from({ length: 11 }, (_, index) => ({
      quarantine_id: `30000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
      raw_name: `Bản ghi ${index + 1}`, source_name: index === 10 ? "USER_FEEDBACK" : "WIKIDATA",
      failure_reason: "WRONG_HOURS", resolution_status: "OPEN",
    }));
    return fulfillApi(route, { items: items.slice(offset, offset + limit), total: items.length });
  });
  await page.route("**/api/v1/analytics/coverage/gold**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    const drill = params.get("province_code") === "01";
    return fulfillApi(route, {
      release_id: releaseId, processing_date: "2026-12-26", date_key: 20261226,
      provinces: drill ? rows.slice(0, 1) : rows,
      source_names: ["WIKIDATA"], search_count: 78, zero_result_count: 3,
      search_demand_daily: [{ date_key: 20261226, search_count: 78, zero_result_count: 3 }],
      affiliate_clicks: { HOTEL: 3, FOOD: 2, ACTIVITY: 1, TRANSPORT: 0 },
      destinations: drill ? { total: 1, items: [{ destination_id: tripId, canonical_name: "Bảo tàng",
        source_name: "WIKIDATA", has_opening_hours: false, has_ticket_price: false }] } : { total: 0, items: [] },
    });
  });
  await page.route(`**/api/v1/destinations/${tripId}/lineage`, (route) => fulfillApi(route, {
    destination_id: tripId, canonical_name: "Bảo tàng", lineage_records: [{
      lineage_id: tripId, bronze_object_uri: "s3://bronze/fixture", silver_record_id: "silver-test", gold_snapshot_id: "42",
    }],
  }));
  const binary = Buffer.from([0x50, 0x41, 0x52, 0x31, 0x00, 0xff, 0x03]);
  await page.route("**/api/v1/analytics/coverage/export?**", (route) => {
    expect(route.request().headers().authorization).toBe("Bearer data-admin-fixture");
    const params = new URL(route.request().url()).searchParams;
    expect(Object.fromEntries(params)).toMatchObject({
      release_id: releaseId, source_name: "WIKIDATA", date_from: "2026-12-25", format: "parquet",
    });
    return route.fulfill({ status: 200, body: binary, contentType: "application/vnd.apache.parquet" });
  });

  await page.goto("/data-portal");
  const table = page.getByRole("table", { name: "Độ phủ theo tỉnh" });
  await expect(table.getByRole("row")).toHaveCount(35);
  await expect(table.getByRole("row").last()).toContainText("Tỉnh 34");
  await expect(table.getByRole("row").nth(1)).toContainText("Thiếu 2");
  await expect(page.getByRole("list", { name: "Lượt tìm theo ngày" })).toContainText("2026-12-26");
  await expect(page.getByText("Không sẵn sàng", { exact: true })).toBeVisible();
  healthReady = true;
  await page.getByRole("button", { name: "Tải lại dữ liệu" }).click();
  await expect(page.getByText("Sẵn sàng", { exact: true })).toBeVisible();
  await expect(page.getByText("Bản ghi 6 (WIKIDATA)")).toBeVisible();
  await page.getByRole("button", { name: "Trang sau hàng đợi" }).click();
  await expect(page.getByText("Bản ghi 11 (USER_FEEDBACK)")).toBeVisible();
  await page.getByRole("button", { name: "Tỉnh 1", exact: true }).click();
  await page.getByRole("button", { name: "Truy vết Bảo tàng" }).click();
  await expect(page.getByText(/s3:\/\/bronze\/fixture/)).toBeVisible();
  await page.getByLabel("Nguồn dữ liệu Gold").selectOption("WIKIDATA");
  await page.getByLabel("Từ ngày Gold").fill("2026-12-25");
  await page.getByRole("button", { name: "Áp dụng bộ lọc Gold" }).click();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Tải Parquet" }).click();
  const download = await downloadPromise;
  expect(await readFile(await download.path())).toEqual(binary);
});
