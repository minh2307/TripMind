import { expect, fulfillApi, test } from "./fixtures";

const JARGON = /OSM_OVERPASS_GEOFABRIK|DQ\s*[≥0-9]|UNVERIFIED|Gold DB|Golden Seed|POI|RAG|pgvector|HNSW|Valhalla|Non-OTA|0% Hallucination/;

test("home and /ai render Stitch AI hero, load coastal image, and filter sections cleanly", async ({ page }) => {
  await page.route("**/api/v1/destinations?**", (route) =>
    fulfillApi(route, { items: [], total: 31, page: 1, page_size: 4 })
  );
  await page.route("**/api/v1/admin-units?**", (route) =>
    fulfillApi(route, { items: [{ id: "u-48", unit_code: "48", name: "Đà Nẵng", level_type: "PROVINCE_CITY" }] })
  );

  for (const route of ["/", "/ai"]) {
    await page.goto(route);
    await expect(page.getByRole("heading", { name: /Hỏi đáp du lịch cùng AI\./ })).toBeVisible();
    await expect(page.getByText(/31 địa điểm/)).toBeVisible();
    await expect(page.getByText(JARGON)).toHaveCount(0);

    const heroImg = page.locator("img[alt='Bờ biển Việt Nam nắng sớm trong xanh']");
    await expect(heroImg).toBeVisible();
    await expect
      .poll(async () =>
        heroImg.evaluate((el) => el instanceof HTMLImageElement && el.complete && el.naturalWidth > 0)
      )
      .toBe(true);
  }

  await page.getByRole("button", { name: "Lịch trình đề xuất" }).click();
  await expect(page.getByTestId("showcase-itinerary")).toBeVisible();
  await expect(page.getByTestId("showcase-places")).toHaveCount(0);
  await expect(page.getByTestId("showcase-weather")).toHaveCount(0);

  await page.getByRole("button", { name: "Dự phòng thời tiết" }).click();
  await expect(page.getByTestId("showcase-weather")).toBeVisible();
  await expect(page.getByTestId("showcase-itinerary")).toHaveCount(0);

  await page.getByRole("button", { name: "Tất cả trả lời" }).click();
  await expect(page.getByTestId("showcase-itinerary")).toBeVisible();
  await expect(page.getByTestId("showcase-places")).toBeVisible();
  await expect(page.getByTestId("showcase-weather")).toBeVisible();
});

test("signed-in traveler submits AI question and sees grounded answer without internal source names", async ({
  page,
  traveler,
}) => {
  void traveler;
  await page.route("**/api/v1/destinations?**", (route) =>
    fulfillApi(route, { items: [], total: 31, page: 1, page_size: 4 })
  );
  await page.route("**/api/v1/admin-units?**", (route) =>
    fulfillApi(route, { items: [{ id: "u-48", unit_code: "48", name: "Đà Nẵng", level_type: "PROVINCE_CITY" }] })
  );

  let receivedQuestion = "";
  await page.route("**/api/v1/ai/knowledge-query", async (route) => {
    const body = route.request().postDataJSON() as { question?: string };
    receivedQuestion = body.question || "";
    await fulfillApi(route, {
      answer: "Bạn nên ghé Chợ Cồn để thưởng thức mì Quảng và bánh bèo.",
      grounded: true,
      refused_out_of_scope: false,
      citations: [
        {
          destination_id: "dest-1",
          canonical_name: "Chợ Cồn Đà Nẵng",
          province_code: "48",
          source_name: "OSM_OVERPASS_GEOFABRIK",
          similarity: 0.91,
        },
      ],
      latency_ms: 420,
      cached: false,
    });
  });

  await page.goto("/");
  await page.getByLabel("Đặt câu hỏi du lịch cho TripMind AI").fill("Ăn gì ở Đà Nẵng?");
  await page.getByRole("button", { name: "Gửi yêu cầu" }).click();

  expect(receivedQuestion).toBe("Ăn gì ở Đà Nẵng?");
  await expect(page.getByText("Bạn nên ghé Chợ Cồn để thưởng thức mì Quảng và bánh bèo.")).toBeVisible();
  await expect(page.getByRole("link", { name: /Chợ Cồn Đà Nẵng/ })).toBeVisible();
  await expect(page.getByText(JARGON)).toHaveCount(0);
});
