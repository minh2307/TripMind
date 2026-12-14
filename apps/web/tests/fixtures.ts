import { expect, test as base, type Route } from "@playwright/test";

export const tripId = "11111111-1111-4111-8111-111111111111";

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
