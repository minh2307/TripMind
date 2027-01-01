import assert from "node:assert/strict";
import { test } from "node:test";

import {
  formatDate,
  formatDistance,
  formatDuration,
  formatOpeningHours,
  formatTicketPrice,
  getDateForDayNumber,
} from "./format.ts";
import { buildMapHtml, scriptJson, validPoints } from "./map-html.ts";
import { validateDateRange, validateEmail, validatePassword } from "./validation.ts";

test("prices, dates and durations read as a Vietnamese traveler expects", () => {
  assert.equal(formatTicketPrice(0), "Miễn phí");
  assert.equal(formatTicketPrice(null), "Chưa rõ");
  assert.match(formatTicketPrice(150000), /^150\.000\s₫$/);
  assert.equal(formatDate("2027-02-09"), "09/02/2027");
  assert.equal(formatDuration(45), "45 phút");
  assert.equal(formatDuration(120), "2 giờ");
  assert.equal(formatDuration(135), "2 giờ 15 phút");
  assert.equal(formatDistance(null), "Chưa rõ");
  assert.equal(getDateForDayNumber("2027-01-31", 2), "2027-02-01");
});

test("opening hours fall back to 'unverified' instead of showing broken data", () => {
  const unknown = "Chưa có dữ liệu xác minh";
  assert.equal(formatOpeningHours(null), unknown);
  assert.equal(formatOpeningHours({ rules: [{ days: ["Xx"], state: "open" }] }), unknown);
  assert.equal(
    formatOpeningHours({
      rules: [{ days: ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"], state: "open", intervals: [{ start: "08:00", end: "17:00", ends_next_day: false }] }],
    }),
    "Hằng ngày: 08:00–17:00",
  );
});

test("a place name cannot break out of the map page script", () => {
  const hostile = `</script><script>alert("x")</script>`;
  const html = buildMapHtml([{ id: "1", label: hostile, latitude: 16, longitude: 108 }], "https://tiles.example/{z}/{x}/{y}.png");
  assert.equal(html.includes(hostile), false);
  assert.equal(html.split("</script>").length - 1, 2, "only the two script tags of the page itself");
  assert.deepEqual(JSON.parse(scriptJson({ label: hostile })), { label: hostile });
});

test("the map page brings its own code and loads only tiles from the network", () => {
  const html = buildMapHtml([{ id: "1", label: "Hội An", latitude: 15.88, longitude: 108.33 }], "https://tiles.example/{z}/{x}/{y}.png");
  assert.equal(/<script[^>]+src=/.test(html), false);
  assert.equal(/<link[^>]+href=/.test(html), false);
  assert.match(html, /Leaflet 1\.9\.4/);
});

test("points without usable coordinates never reach the map", () => {
  const kept = validPoints([
    { id: "a", label: "A", latitude: 16, longitude: 108 },
    { id: "b", label: "B", latitude: Number.NaN, longitude: 108 },
    { id: "c", label: "C", latitude: 200, longitude: 108 },
  ]);
  assert.deepEqual(kept.map((p) => p.id), ["a"]);
});

test("sign-up validation matches the API limits", () => {
  assert.equal(validateEmail("ten@tripmind.vn"), undefined);
  assert.ok(validateEmail("ten@"));
  assert.ok(validatePassword("1234567"));
  assert.equal(validatePassword("12345678"), undefined);
  assert.ok(validateDateRange("2027-02-10", "2027-02-09").endDate);
  assert.deepEqual(validateDateRange("2027-02-10", "2027-02-10"), {});
});
