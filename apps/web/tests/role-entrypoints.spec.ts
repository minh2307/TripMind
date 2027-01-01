import { emptyGoldReport, expect, fulfillApi, test, tripId } from "./fixtures";

const roleDestinations = [
  { role: "TRAVELER", route: "/explore" },
  { role: "TOUR_GUIDE", route: "/guide/studio" },
  { role: "DATA_ADMIN", route: "/data-portal" },
] as const;

for (const { role, route: destination } of roleDestinations) {
  test(`${role} can start from public landing and signs in to the assigned workspace`, async ({ page }) => {
    await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [], slots: [], by_service_group: [] }));
    await page.route("**/ready", (route) => fulfillApi(route, { status: "ready" }));
    await page.route("**/api/v1/analytics/coverage/gold?**", (route) => fulfillApi(route, emptyGoldReport));
    const user = { id: tripId, role, display_name: "Fixture User", email: "fixture@example.test" };
    await page.route("**/api/v1/auth/login", (route) => fulfillApi(route, { user, role, access_token: "role-fixture" }));
    await page.route("**/api/v1/auth/me", (route) => fulfillApi(route, user));
    await page.goto("/");
    await expect(page.getByRole("link", { name: "Đăng nhập", exact: true }).first()).toBeVisible();
    await page.goto("/login");
    await page.getByLabel("Email").fill(user.email);
    await page.getByLabel("Mật khẩu", { exact: true }).fill("fixture-password");
    await page.getByRole("button", { name: "Đăng nhập", exact: true }).last().click();
    await expect(page).toHaveURL((url) => url.pathname === destination);
    if (role === "TRAVELER") {
      await page.goto("/data-portal");
      await expect(page.getByRole("heading", { name: "Trang này dành cho quản trị viên" })).toBeVisible();
    }
  });
}
