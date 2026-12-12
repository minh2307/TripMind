import { expect, fulfillApi, test, tripId } from "./fixtures";

test("public POI popup displays markup in a name as literal text", async ({ page }) => {
  const name = '<span onclick="">Điểm đến A & B</span>';
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [] }));
  await page.route("**/api/v1/destinations?**", async (route) => {
    expect(route.request().headers().authorization).toBeUndefined();
    await fulfillApi(route, {
      total: 1,
      items: [{
        destination_id: tripId,
        canonical_name: name,
        latitude: 16.05,
        longitude: 108.2,
        category: "CULTURE",
        province_code: "48",
        primary_source: "TEST",
        verification_status: "VERIFIED",
        data_quality_score: 90,
      }],
    });
  });

  await page.goto("/explore");
  await page.locator(".maplibregl-marker").and(page.getByTitle(name, { exact: true })).click();
  const popup = page.locator(".maplibregl-popup-content");
  await expect(popup).toContainText(name);
  await expect(popup.locator("[onclick]")).toHaveCount(0);
});
