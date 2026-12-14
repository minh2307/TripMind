import { expect, test } from "@playwright/test";

test("logout keeps the session until the API confirms revocation", async ({ page }) => {
  const token = "browser-fixture-token";
  await page.addInitScript(({ token }) => {
    localStorage.setItem("tripmind_token", token);
  }, { token });
  await page.route("**/api/v1/auth/me", route => route.fulfill({
    json: { id: "test-user", display_name: "Traveler", role: "TRAVELER" },
  }));

  let attempts = 0;
  await page.route("**/api/v1/auth/logout", async route => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().headers().authorization).toBe(`Bearer ${token}`);
    attempts += 1;
    if (attempts === 1) {
      await route.fulfill({ status: 503, json: { error_code: "SECURITY_STORE_UNAVAILABLE" } });
      return;
    }
    await route.fulfill({ status: 204 });
  });

  await page.goto("/");
  const logout = page.getByRole("button", { name: "Đăng xuất", exact: true });
  await logout.click();
  await expect(page.getByText(/Chưa thể đăng xuất/)).toHaveAttribute("role", "alert");
  expect(await page.evaluate(() => localStorage.getItem("tripmind_token"))).toBe(token);
  await logout.click();
  await expect(logout).toHaveCount(0);
  expect(attempts).toBe(2);
  expect(await page.evaluate(() => localStorage.getItem("tripmind_token"))).toBeNull();
});
