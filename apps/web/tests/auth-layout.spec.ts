import { expect, fulfillApi, test } from "./fixtures";

test("direct visit to login falls back to home when clicking back", async ({ page }) => {
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [], total: 0 }));
  await page.goto("/login");
  await page.getByRole("button", { name: "Quay lại" }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("login and register hide the navbar, show a working back button, and load the Ha Long Bay image", async ({ page }) => {
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [], total: 0 }));

  for (const route of ["/login", "/register"]) {
    await page.goto(route);
    await expect(page.locator("header")).toHaveCount(0);
    await expect(page.getByText(/Plan B|Offline|Seed/)).toHaveCount(0);

    const backButton = page.getByRole("button", { name: "Quay lại" });
    await expect(backButton).toBeVisible();

    const img = page.locator("img[alt='Phong cảnh vịnh Hạ Long Việt Nam']:visible").first();
    await expect(img).toBeVisible();
    await expect
      .poll(async () =>
        img.evaluate((el) => el instanceof HTMLImageElement && el.complete && el.naturalWidth > 0),
      )
      .toBe(true);
  }

  // Navigating from an in-app page returns to that previous page
  await page.goto("/explore");
  await page.getByRole("link", { name: "Đăng nhập" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByRole("button", { name: "Quay lại" }).click();
  await expect(page).toHaveURL(/\/explore$/);
});

test("navbar spans full viewport width on wide screens", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.route("**/api/v1/**", (route) => fulfillApi(route, { items: [], total: 0 }));
  await page.goto("/");

  const navContainer = page.locator("header > div").first();
  const box = await navContainer.boundingBox();
  expect(box).not.toBeNull();
  expect(box!.width).toBe(1600);
});

test("mobile auth view keeps the back button and Ha Long Bay banner image visible", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/register");

  await expect(page.locator("header")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Quay lại" })).toBeVisible();

  const img = page.locator("img[alt='Phong cảnh vịnh Hạ Long Việt Nam']:visible").first();
  await expect(img).toBeVisible();
  await expect
    .poll(async () =>
      img.evaluate((el) => el instanceof HTMLImageElement && el.complete && el.naturalWidth > 0),
    )
    .toBe(true);
});
