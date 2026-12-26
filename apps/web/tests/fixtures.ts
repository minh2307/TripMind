import { expect, test as base, type Route } from "@playwright/test";

export const tripId = "11111111-1111-4111-8111-111111111111";

export const emptyGoldReport = {
  release_id: "a".repeat(64), processing_date: "2026-12-26", date_key: null,
  provinces: [], source_names: [], search_count: 0, zero_result_count: 0,
  search_demand_daily: [], affiliate_clicks: { HOTEL: 0, FOOD: 0, ACTIVITY: 0, TRANSPORT: 0 },
  destinations: { total: 0, items: [] },
};

export async function fulfillApi(route: Route, body: unknown) {
  await route.fulfill({ json: body });
}

export const test = base.extend<{ traveler: void }>({
  traveler: async ({ page }, runTest) => {
    const token = "browser-fixture-token";
    await page.addInitScript((value) => localStorage.setItem("tripmind_token", value), token);
    await page.route("**/api/v1/auth/me", async (route) => {
      expect(route.request().headers().authorization).toBe(`Bearer ${token}`);
      await fulfillApi(route, {
        id: tripId,
        email: "traveler@example.test",
        display_name: "Traveler",
        role: "TRAVELER",
      });
    });
    await runTest();
  },
});

export { expect };
