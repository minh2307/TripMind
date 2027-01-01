import { expect, test, type Page } from "@playwright/test";

const enabled = process.env.TRIPMIND_E2E_DISPOSABLE === "1";
test.use({ trace: "off", screenshot: "off", video: "off" });

function apiOrigin() {
  const url = new URL(process.env.TRIPMIND_E2E_API_URL ?? "http://localhost:8000");
  if (!["localhost", "127.0.0.1", "[::1]"].includes(url.hostname) ||
      url.protocol !== "http:" || url.username || url.password || url.pathname !== "/" || url.search || url.hash) {
    throw new Error("TRIPMIND_E2E_API_URL must be the loopback HTTP origin of a disposable API.");
  }
  return url.origin;
}

async function allowDisposableApi(page: Page) {
  const origin = apiOrigin();
  await page.route("**/api/v1/**", (route) => new URL(route.request().url()).origin === origin
    ? route.continue() : route.abort("blockedbyclient"));
}

async function login(page: Page, role: "TRAVELER" | "TOUR_GUIDE" | "DATA_ADMIN", destination: string) {
  const email = process.env[`TRIPMIND_E2E_${role}_EMAIL`];
  const password = process.env[`TRIPMIND_E2E_${role}_PASSWORD`];
  if (!email || !password) throw new Error(`Set the disposable ${role} email and password in the environment.`);
  await allowDisposableApi(page);
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).last().click();
  await expect(page).toHaveURL((url) => url.pathname === destination);
}

test.describe("disposable stack", () => {
  test.skip(!enabled, "Requires an explicitly configured disposable API and seeded role accounts");

  test("traveler builds a trip from live Gold, then a guest opens its share", async ({ page, browser, baseURL }) => {
    await login(page, "TRAVELER", "/explore");
    await page.goto("/trips");
    await page.getByRole("button", { name: "+ Tạo tuyến đi mới" }).click();
    const title = `Nghiệm thu ${Date.now()}`;
    const date = new Date(Date.now() + 86_400_000).toISOString().slice(0, 10);
    await page.getByLabel("Tên tuyến đi").fill(title);
    await page.getByLabel("Ngày bắt đầu").fill(date);
    await page.getByLabel("Ngày kết thúc").fill(date);
    await page.getByRole("button", { name: "Tạo", exact: true }).click();
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
    const add = page.getByRole("button", { name: "+ Thêm", exact: true });
    for (let index = 0; index < 3; index += 1) await add.nth(index).click();
    const saved = page.waitForResponse((response) =>
      response.request().method() === "PUT" && response.url().endsWith("/stops"));
    await page.getByRole("button", { name: "Lưu lộ trình" }).click();
    expect((await saved).status()).toBe(200);
    await page.getByRole("button", { name: "Chia sẻ tuyến đi" }).click();
    const share = page.getByRole("link", { name: /^\/shared\// });
    await expect(share).toBeVisible();
    const sharePath = await share.getAttribute("href");
    const guest = await browser.newPage({ baseURL });
    try {
      await allowDisposableApi(guest);
      await guest.goto(sharePath!);
      await expect(guest.getByRole("heading", { name: title })).toBeVisible();
      await expect(guest.getByText("3 điểm dừng", { exact: true })).toBeVisible();
    } finally {
      await guest.close();
    }
  });

  test("guide and data admin reach their real protected workspaces", async ({ page }) => {
    await login(page, "TOUR_GUIDE", "/guide/studio");
    await expect(page.getByRole("heading", { name: "Điều phối chuyến đi trực tiếp" })).toBeVisible();
    await page.evaluate(() => localStorage.removeItem("tripmind_token"));
    await login(page, "DATA_ADMIN", "/data-portal");
    await expect(page.getByRole("table", { name: "Độ phủ theo tỉnh" }).getByRole("row")).toHaveCount(35);
  });
});
