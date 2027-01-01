/** Builds the map page shown in a WebView (native) or an iframe (web). Pure, so `node --test` can load it. */

import { LEAFLET_CSS, LEAFLET_JS } from "./leaflet-assets.ts";

export interface MapPoint {
  id: string;
  label: string;
  latitude: number;
  longitude: number;
  /** 1-based position in an itinerary; shown on the marker instead of a dot. */
  order?: number;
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

export function buildMapHtml(points: MapPoint[], tileUrl: string, connect = false): string {
  const data = scriptJson({ points: validPoints(points), tileUrl, connect });
  // Leaflet draws raster tiles with plain DOM, so the map also works in WebViews without WebGL.
  // It is embedded, not fetched: only map tiles come from the network.
  return `<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<style>${LEAFLET_CSS}</style>
<style>
  html, body, #map { margin: 0; height: 100%; font-family: -apple-system, Roboto, sans-serif; }
  #map { background: #E2E8F0; }
  #fallback { display: none; height: 100%; box-sizing: border-box; align-items: center; justify-content: center; padding: 16px; text-align: center; color: #475569; background: #F8FAFC; }
  .pin { min-width: 26px; height: 26px; padding: 0 4px; box-sizing: border-box; border-radius: 13px; background: #006591; color: #fff; border: 2px solid #fff; box-shadow: 0 1px 4px rgba(15,23,42,.4); font-size: 12px; font-weight: 700; display: flex; align-items: center; justify-content: center; }
</style>
</head>
<body>
<div id="map"></div>
<div id="fallback">Không tải được bản đồ. Kiểm tra kết nối mạng rồi thử lại.</div>
<script>${LEAFLET_JS}</script>
<script>
(function () {
  var data = ${data};
  function send(message) {
    var text = JSON.stringify(message);
    if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(text);
    else if (window.parent !== window) window.parent.postMessage(text, "*");
  }
  function fail() {
    document.getElementById("map").style.display = "none";
    document.getElementById("fallback").style.display = "flex";
  }
  if (!window.L) return fail();
  try {
    var map = L.map("map").setView([16.05, 108.2], 5);
    map.attributionControl.setPrefix(false);
    L.tileLayer(data.tileUrl, { maxZoom: 19, attribution: "© OpenStreetMap contributors" }).addTo(map);
    var spots = data.points.map(function (point) { return [point.latitude, point.longitude]; });
    data.points.forEach(function (point, index) {
      var pin = document.createElement("div");
      pin.className = "pin";
      pin.textContent = point.order ? String(point.order) : "";
      var label = document.createElement("span");
      label.textContent = point.label;
      L.marker(spots[index], { icon: L.divIcon({ className: "", html: pin, iconSize: [26, 26], iconAnchor: [13, 13] }), title: point.label, keyboard: false })
        .addTo(map)
        .bindPopup(label, { closeButton: false, offset: [0, -8] })
        .on("click", function () { send({ type: "select", id: point.id }); });
    });
    if (data.connect && spots.length > 1) L.polyline(spots, { color: "#0EA5E9", weight: 3, dashArray: "6 5" }).addTo(map);
    if (spots.length === 1) map.setView(spots[0], 14);
    else if (spots.length > 1) map.fitBounds(L.latLngBounds(spots), { padding: [32, 32], maxZoom: 14 });
  } catch (error) {
    fail();
  }
})();
</script>
</body>
</html>`;
}
