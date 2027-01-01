import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";

import { buildMapHtml } from "./map-html.ts";
import { dayRouteLegs, navigationLinks } from "./navigation.ts";
import { toVietnameseStyle } from "./vietnamMap.ts";

const place = (index: number) => ({ label: `Điểm ${index}`, latitude: 16 + index / 100, longitude: 108 + index / 100 });

test("every map names Hoàng Sa and Trường Sa as Vietnamese, even without a base map", () => {
  const html = buildMapHtml([], null);
  assert.match(html, /Quần đảo Hoàng Sa","unit":"TP\. Đà Nẵng, Việt Nam/);
  assert.match(html, /Quần đảo Trường Sa","unit":"Tỉnh Khánh Hòa, Việt Nam/);
});

test("the base map's own names and borders are left out around both archipelagos", () => {
  const style = toVietnameseStyle({
    version: 8,
    sources: {},
    layers: [
      { id: "city", type: "symbol", source: "x", "source-layer": "place", layout: { "text-field": ["get", "name:nonlatin"] } },
      { id: "border", type: "line", source: "x", "source-layer": "boundary" },
    ],
  });
  for (const layer of style.layers.slice(0, 2)) assert.match(JSON.stringify(layer), /\["!",\["within",/);
  assert.match(JSON.stringify(style.layers[0]), /"name:vi"/);
  assert.match(JSON.stringify(style.sources), /Đảo Trường Sa Lớn/);
});

const webCopy = new URL("../../../web/src/lib/vietnamMap.ts", import.meta.url);
test("the app and the website label the map the same way", { skip: !existsSync(webCopy) }, () => {
  assert.equal(readFileSync(new URL("./vietnamMap.ts", import.meta.url), "utf8"), readFileSync(webCopy, "utf8"));
});

test("each platform is offered the map apps it can open", () => {
  const bridge = { label: "Chùa Cầu (Hội An)", latitude: 15.8771, longitude: 108.326 };
  assert.deepEqual(navigationLinks(bridge, "ios").map(({ app }) => app), ["Google Maps", "Apple Maps", "Waze"]);
  const android = navigationLinks(bridge, "android");
  assert.deepEqual(android.map(({ app }) => app), ["Google Maps", "Waze", "App khác"]);
  assert.equal(decodeURIComponent(android[2].url), "geo:0,0?q=15.8771,108.326(Chùa Cầu  Hội An)");
  for (const { url } of android) assert.ok(decodeURIComponent(url).includes("15.8771,108.326"));
});

test("a long day is split so Google Maps keeps every stop", () => {
  const legs = dayRouteLegs([1, 2, 3, 4, 5].map(place));
  assert.deepEqual(legs.map(({ label }) => label), ["Google Maps: điểm 1–4 trong ngày", "Google Maps: điểm 5 trong ngày"]);
  const first = new URL(legs[0].url).searchParams;
  assert.equal(first.get("waypoints"), "16.01,108.01|16.02,108.02|16.03,108.03");
  assert.equal(first.get("destination"), "16.04,108.04");
  assert.equal(first.get("origin"), null);
  assert.deepEqual(dayRouteLegs([place(1)]), []);
});
