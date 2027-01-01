/** Builds the map page shown in a WebView (native) or an iframe (web). Pure, so `node --test` can load it. */

import type { StyleSpecification } from "maplibre-gl";

import { MAPLIBRE_CSS, MAPLIBRE_JS } from "./maplibre-assets.ts";
import { ARCHIPELAGOS, ATTRIBUTION_VISIBLE_MS, VIETNAM_BOUNDS } from "./vietnamMap.ts";

export interface MapPoint {
  id: string;
  label: string;
  latitude: number;
  longitude: number;
  /** 1-based position in an itinerary; shown on the marker instead of a dot. */
  order?: number;
  /** Itinerary day; the line between stops is broken where the day changes. */
  day?: number;
}

/** JSON that is safe inside a <script> block: a place name may not close the tag or break a JS string. */
export function scriptJson(value: unknown): string {
  return JSON.stringify(value)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/&/g, "\\u0026")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

export function validPoints(points: MapPoint[]): MapPoint[] {
  return points.filter(
    (p) => Number.isFinite(p.latitude) && Number.isFinite(p.longitude) && Math.abs(p.latitude) <= 90 && Math.abs(p.longitude) <= 180,
  );
}

/** `style` is the base map from `toVietnameseStyle`, or null to show the points on a plain background. */
export function buildMapHtml(points: MapPoint[], style: StyleSpecification | null, connect = false): string {
  const data = scriptJson({ points: validPoints(points), style, connect, archipelagos: ARCHIPELAGOS, vietnam: VIETNAM_BOUNDS });
  // MapLibre is embedded, not fetched: only map data comes from the network.
  return `<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<style>${MAPLIBRE_CSS}</style>
<style>
  html, body, #map { margin: 0; height: 100%; font-family: -apple-system, Roboto, sans-serif; }
  #map { background: #E2E8F0; }
  #fallback { display: none; height: 100%; box-sizing: border-box; align-items: center; justify-content: center; padding: 16px; text-align: center; color: #475569; background: #F8FAFC; font-size: 14px; }
  .pin { min-width: 30px; height: 30px; padding: 0 4px; box-sizing: border-box; border-radius: 15px; background: #006591; color: #fff; border: 2px solid #fff; box-shadow: 0 1px 4px rgba(15,23,42,.4); font: 700 12px -apple-system, Roboto, sans-serif; }
  .islands { pointer-events: none; text-align: center; color: #1E3A5F; font-size: 11px; font-weight: 700; line-height: 1.2; text-shadow: 0 0 3px #fff, 0 0 3px #fff; }
  .islands small { display: block; font-size: 10px; font-weight: 500; }
  .overlay { position: absolute; z-index: 2; left: 8px; box-sizing: border-box; border: 1px solid #E2E8F0; border-radius: 8px; background: #fff; color: #0F172A; font: 600 13px -apple-system, Roboto, sans-serif; }
  #whole { top: 8px; min-height: 40px; padding: 0 12px; }
  #notice { display: none; top: 56px; right: 56px; padding: 8px 12px; font-weight: 400; }
  #notice button { min-height: 32px; padding: 0 4px; border: 0; background: none; color: #006591; font: inherit; font-weight: 600; text-decoration: underline; }
  .maplibregl-popup-content { padding: 10px 12px; font-size: 13px; font-weight: 600; color: #0F172A; }
</style>
</head>
<body>
<div id="map"></div>
<button id="whole" class="overlay" type="button">Cả nước</button>
<div id="notice" class="overlay" role="status">Chưa tải được nền bản đồ. Vị trí các điểm vẫn đúng. <button type="button">Tải lại</button></div>
<div id="fallback">Máy này chưa hiển thị được bản đồ. Danh sách địa điểm vẫn dùng bình thường.</div>
<script>${MAPLIBRE_JS}</script>
<script>
(function () {
  var data = ${data};
  var notice = document.getElementById("notice");
  var whole = document.getElementById("whole");
  function send(message) {
    var text = JSON.stringify(message);
    if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(text);
    else if (window.parent !== window) window.parent.postMessage(text, "*");
  }
  function showNotice(visible) { notice.style.display = visible ? "block" : "none"; }
  try {
    var map = new maplibregl.Map({
      container: "map",
      style: data.style || { version: 8, sources: {}, layers: [{ id: "background", type: "background", paint: { "background-color": "#E8EEF2" } }] },
      bounds: data.vietnam,
      dragRotate: false,
      pitchWithRotate: false,
      // One finger keeps scrolling the screen; two fingers move the map.
      cooperativeGestures: true,
      locale: {
        "NavigationControl.ZoomIn": "Phóng to",
        "NavigationControl.ZoomOut": "Thu nhỏ",
        "AttributionControl.ToggleAttribution": "Hiện hoặc ẩn nguồn bản đồ",
        "CooperativeGesturesHandler.WindowsHelpText": "Giữ Ctrl và cuộn để phóng to bản đồ",
        "CooperativeGesturesHandler.MacHelpText": "Giữ ⌘ và cuộn để phóng to bản đồ",
        "CooperativeGesturesHandler.MobileHelpText": "Dùng hai ngón tay để di chuyển bản đồ"
      }
    });
  } catch (error) {
    document.getElementById("map").style.display = "none";
    whole.style.display = "none";
    document.getElementById("fallback").style.display = "flex";
    return;
  }
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  whole.onclick = function () { map.fitBounds(data.vietnam, { padding: 8, duration: 500 }); };
  notice.querySelector("button").onclick = function () { send({ type: "retry" }); };
  showNotice(!data.style);
  map.on("error", function (event) { if (event.sourceId === "openmaptiles") showNotice(true); });
  map.on("sourcedata", function (event) { if (event.sourceId === "openmaptiles" && event.tile) showNotice(false); });

  data.archipelagos.forEach(function (item) {
    var label = document.createElement("div");
    label.className = "islands";
    label.textContent = item.name;
    var unit = document.createElement("small");
    unit.textContent = "(" + item.unit + ")";
    label.append(unit);
    new maplibregl.Marker({ element: label, anchor: item.anchor, offset: item.offset }).setLngLat(item.lngLat).addTo(map);
    label.setAttribute("aria-label", item.name + " (" + item.unit + ")");
  });

  setTimeout(function () {
    var source = document.querySelector(".maplibregl-ctrl-attrib.maplibregl-compact");
    if (source) source.classList.remove("maplibregl-compact-show");
  }, ${ATTRIBUTION_VISIBLE_MS});

  var bounds = new maplibregl.LngLatBounds();
  data.points.forEach(function (point) {
    var spot = [point.longitude, point.latitude];
    bounds.extend(spot);
    var pin = document.createElement("button");
    pin.type = "button";
    pin.className = "pin";
    pin.textContent = point.order ? String(point.order) : "";
    pin.onclick = function () { send({ type: "select", id: point.id }); };
    new maplibregl.Marker({ element: pin })
      .setLngLat(spot)
      .setPopup(new maplibregl.Popup({ offset: 18, closeButton: false }).setText(point.label))
      .addTo(map);
    pin.setAttribute("aria-label", (point.order ? point.order + ". " : "") + point.label);
  });

  if (data.connect) {
    map.on("load", function () {
      var lines = [];
      data.points.slice(1).forEach(function (point, index) {
        var previous = data.points[index];
        if ((previous.day || 1) === (point.day || 1)) lines.push([[previous.longitude, previous.latitude], [point.longitude, point.latitude]]);
      });
      map.addSource("itinerary", { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: lines } } });
      map.addLayer({ id: "itinerary", type: "line", source: "itinerary", paint: { "line-color": "#64748B", "line-width": 2, "line-dasharray": [2, 2] } });
    });
  }

  if (data.points.length === 1) {
    map.jumpTo({ center: bounds.getCenter(), zoom: 14 });
  } else if (data.points.length > 1) {
    // Places far apart: show the whole country, both archipelagos included.
    var nationwide = bounds.getNorth() - bounds.getSouth() > 5 || bounds.getEast() - bounds.getWest() > 5;
    map.fitBounds(nationwide ? bounds.extend(data.vietnam) : bounds, { padding: nationwide ? 8 : 40, maxZoom: 14, duration: 0 });
  }
})();
</script>
</body>
</html>`;
}
