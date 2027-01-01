import type maplibregl from "maplibre-gl";
import { dayRouteLegs, navigationLinks, routeOnMap } from "../src/lib/navigation";
import { toVietnameseStyle } from "../src/lib/vietnamMap";
import { expect, fulfillApi, test, tripId } from "./fixtures";

const place = (index: number) => ({ label: `Điểm ${index}`, latitude: 16 + index / 100, longitude: 108 + index / 100 });

test("the base map keeps only Vietnamese names on Hoàng Sa and Trường Sa", () => {
  const style = toVietnameseStyle({
    version: 8,
    sources: {},
    layers: [
      { id: "city", type: "symbol", source: "x", "source-layer": "place", filter: ["==", ["get", "class"], "city"], layout: { "text-field": ["get", "name:nonlatin"] } },
      { id: "border", type: "line", source: "x", "source-layer": "boundary" },
      { id: "shield", type: "symbol", source: "x", "source-layer": "road", layout: { "text-field": ["to-string", ["get", "ref"]] } },
    ],
  } as maplibregl.StyleSpecification);
  const [city, border, shield, islands] = style.layers as maplibregl.SymbolLayerSpecification[];
  expect(city.layout?.["text-field"]).toEqual(["coalesce", ["get", "name:vi"], ["get", "name:latin"], ["get", "name"]]);
  expect(shield.layout?.["text-field"]).toEqual(["to-string", ["get", "ref"]]);
  for (const layer of [city, border, shield]) expect(JSON.stringify(layer.filter)).toContain('["!",["within",');
  expect(islands.id).toBe("vietnam-islands");
  expect(JSON.stringify(style.sources["vietnam-islands"])).toContain("Đảo Trường Sa Lớn");
});

test("navigation links start from the traveler's position and keep every stop of a long day", () => {
  const links = navigationLinks({ label: "Chùa Cầu (Hội An)", latitude: 15.8771, longitude: 108.326 }, true);
  expect(links.map(({ app }) => app)).toEqual(["Google Maps", "Apple Maps", "Waze", "App khác"]);
  for (const { href } of links) expect(decodeURIComponent(href)).toContain("15.8771,108.326");
  expect(decodeURIComponent(links[3].href)).toBe("geo:0,0?q=15.8771,108.326(Chùa Cầu  Hội An)");
  expect(navigationLinks(place(1))).toHaveLength(3);

  const legs = dayRouteLegs([1, 2, 3, 4, 5, 6].map(place));
  expect(legs.map(({ first, last }) => [first, last])).toEqual([[1, 4], [5, 6]]);
  const first = new URL(legs[0].href).searchParams;
  expect(first.get("waypoints")).toBe("16.01,108.01|16.02,108.02|16.03,108.03");
  expect(first.get("destination")).toBe("16.04,108.04");
  expect(first.get("origin")).toBeNull();
  expect(dayRouteLegs([place(1)])).toEqual([]);
});

test("stops without a road route are joined by a straight line, but only within a day", () => {
  const stops = [{ ...place(1), day_number: 1 }, { ...place(2), day_number: 1 }, { ...place(3), day_number: 2 }];
  expect(routeOnMap(stops)).toEqual({
    road: [], straight: [{ type: "LineString", coordinates: [[108.01, 16.01], [108.02, 16.02]] }],
  });
});

test("the trip map shows both archipelagos, survives a tile outage and does not rebuild while typing", async ({ page, traveler }) => {
  await page.route("https://tiles.openfreemap.org/**", (route) => route.abort());
  await page.route("**/api/v1/destinations?**", (route) => fulfillApi(route, { items: [] }));
  await page.route(`**/api/v1/trips/${tripId}/weather`, (route) => fulfillApi(route, { days: [] }));
  await page.route(`**/api/v1/trips/${tripId}`, (route) => fulfillApi(route, {
    id: tripId, owner_user_id: tripId, title: "Đà Nẵng", start_date: "2026-12-27", end_date: "2026-12-27", transport_mode: "CAR",
    created_at: "2026-12-26T00:00:00Z", route_segments: [], total_distance_km: 8, total_duration_minutes: 15, routing_status: "OK",
    stops: [1, 2].map((index) => ({
      ...place(index), destination_id: `10000000-0000-4000-8000-00000000000${index}`, canonical_name: `Điểm ${index}`, category: "ATTRACTION",
      province_code: "48", verification_status: "VERIFIED", data_quality_score: 90, day_number: 1, stop_order: index, planned_time: "09:00", duration_minutes: 60,
    })),
  }));
  await page.goto(`/trips/${tripId}`);
  await expect(page.getByText("Chưa tải được nền bản đồ")).toBeVisible();
  await expect(page.getByText("Quần đảo Hoàng Sa")).toBeAttached();
  await expect(page.getByText("Quần đảo Trường Sa")).toBeAttached();
  await page.getByRole("button", { name: "Cả nước" }).click();
  await expect(page.getByText("Quần đảo Hoàng Sa")).toBeInViewport();
  await expect(page.getByText("Quần đảo Trường Sa")).toBeInViewport();

  const marker = page.getByRole("button", { name: "1. Điểm 1", exact: true });
  await marker.evaluate((element) => { element.dataset.kept = "yes"; });
  await page.getByRole("button", { name: "Sửa Điểm 1" }).click();
  await page.getByLabel("Ghi chú cá nhân").fill("Gửi xe ở cổng sau");
  await expect(marker).toHaveAttribute("data-kept", "yes");

  await expect(page.getByRole("link", { name: "Đi cả ngày bằng Google Maps" })).toHaveAttribute("href", /destination=16\.02%2C108\.02&waypoints=16\.01%2C108\.01$/);
  await page.getByLabel("Chỉ đường đến Điểm 2").click();
  await expect(page.getByRole("group", { name: "Điểm 2", exact: true }).getByRole("link", { name: "Waze" })).toBeVisible();
});
