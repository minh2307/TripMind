"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import { isAndroid, navigationLinks, type MapRoute } from "@/lib/navigation";
import { ARCHIPELAGOS, ATTRIBUTION_VISIBLE_MS, MAP_STYLE_URL, toVietnameseStyle, VIETNAM_BOUNDS } from "@/lib/vietnamMap";

export interface MapPoint {
  id: string;
  label: string;
  latitude: number;
  longitude: number;
  order?: number;
  category?: string;
}

interface PoiMapProps {
  points: MapPoint[];
  selectedId?: string | null;
  onSelect?: (id: string) => void;
  route?: MapRoute;
  heightClass?: string;
  className?: string;
}

const EMPTY_STYLE: maplibregl.StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "background", type: "background", paint: { "background-color": "#e8eef2" } }],
};

const LOCALE = {
  "AttributionControl.ToggleAttribution": "Hiện hoặc ẩn nguồn bản đồ",
  "NavigationControl.ZoomIn": "Phóng to",
  "NavigationControl.ZoomOut": "Thu nhỏ",
  "GeolocateControl.FindMyLocation": "Vị trí của tôi",
  "GeolocateControl.LocationNotAvailable": "Không lấy được vị trí",
  "CooperativeGesturesHandler.WindowsHelpText": "Giữ Ctrl và cuộn để phóng to bản đồ",
  "CooperativeGesturesHandler.MacHelpText": "Giữ ⌘ và cuộn để phóng to bản đồ",
  "CooperativeGesturesHandler.MobileHelpText": "Dùng hai ngón tay để di chuyển bản đồ",
};

const ROUTE_LAYERS = [
  { id: "tripmind-route-straight", key: "straight", paint: { "line-color": "#64748B", "line-width": 2, "line-dasharray": [2, 2] } },
  { id: "tripmind-route-line", key: "road", paint: { "line-color": "#0EA5E9", "line-width": 4, "line-opacity": 0.85 } },
] as const;

// Các điểm cách nhau xa hơn mức này (độ vĩ hoặc kinh) thì hiện cả nước.
const NATIONWIDE_SPAN = 5;

function drawRoute(map: maplibregl.Map, route: MapRoute) {
  ROUTE_LAYERS.forEach(({ id, key, paint }) => {
    const data: GeoJSON.FeatureCollection = {
      type: "FeatureCollection",
      features: route[key].map((geometry) => ({ type: "Feature", properties: {}, geometry })),
    };
    const source = map.getSource(id) as maplibregl.GeoJSONSource | undefined;
    if (source) {
      source.setData(data);
    } else {
      map.addSource(id, { type: "geojson", data });
      map.addLayer({ id, type: "line", source: id, paint: paint as maplibregl.LineLayerSpecification["paint"] });
    }
  });
}

function popupContent(point: MapPoint, withDirections: boolean) {
  const content = document.createElement("div");
  content.className = "space-y-1 text-[12px]";
  const name = document.createElement("p");
  name.className = "font-semibold text-brand-ink";
  name.textContent = point.label;
  content.append(name);
  if (!withDirections) return content;
  const links = document.createElement("p");
  links.className = "flex flex-wrap gap-x-3 gap-y-1";
  navigationLinks(point, isAndroid()).forEach(({ app, href }) => {
    const link = document.createElement("a");
    link.href = href;
    if (href.startsWith("http")) link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.className = "py-1 font-medium text-primary underline";
    link.textContent = app;
    links.append(link);
  });
  content.append("Chỉ đường bằng:", links);
  return content;
}

function markerClass(selected: boolean) {
  return `flex items-center justify-center rounded-full border-2 border-white font-mono-code text-[11px] font-bold text-white shadow-md ${
    selected ? "h-8 w-8 bg-[#EA580C] ring-4 ring-orange-200" : "h-7 w-7 bg-[#0EA5E9]"
  }`;
}

const NO_ROUTE: MapRoute = { road: [], straight: [] };

export function PoiMap({
  points,
  selectedId,
  onSelect,
  route = NO_ROUTE,
  heightClass = "h-[420px]",
  className,
}: PoiMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<{ id: string; marker: maplibregl.Marker }[]>([]);
  const [mapFailed, setMapFailed] = useState(false);
  const [tilesFailed, setTilesFailed] = useState(false);

  const validPoints = points.filter((p) => Number.isFinite(p.latitude) && Number.isFinite(p.longitude));
  // Trang cha tạo mảng mới mỗi lần vẽ lại; so theo nội dung để bản đồ không tự nhảy khung nhìn.
  const pointsKey = JSON.stringify(validPoints);
  const routeKey = JSON.stringify(route);
  const latest = useRef({ validPoints, route, onSelect, selectedId });
  latest.current = { validPoints, route, onSelect, selectedId };
  const fittedKeyRef = useRef<string | null>(null);

  const loadStyle = useCallback(async () => {
    const map = mapRef.current;
    if (!map) return;
    setTilesFailed(false);
    try {
      const response = await fetch(MAP_STYLE_URL);
      if (!response.ok) throw new Error(`Map style ${response.status}`);
      const style = toVietnameseStyle(await response.json());
      if (mapRef.current === map) map.setStyle(style, { diff: false });
    } catch {
      if (mapRef.current === map) setTilesFailed(true);
    }
  }, []);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    let map: maplibregl.Map;
    try {
      map = new maplibregl.Map({
        container: containerRef.current,
        style: EMPTY_STYLE,
        bounds: VIETNAM_BOUNDS,
        locale: LOCALE,
        dragRotate: false,
        pitchWithRotate: false,
        // Trên màn hình cảm ứng, một ngón tay vẫn cuộn được trang.
        cooperativeGestures: window.matchMedia("(pointer: coarse)").matches,
      });
    } catch {
      setMapFailed(true);
      return;
    }
    mapRef.current = map;
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.GeolocateControl({ positionOptions: { enableHighAccuracy: true } }), "top-right");
    map.on("style.load", () => drawRoute(map, latest.current.route));
    map.on("error", (event) => {
      if ("sourceId" in event && event.sourceId === "openmaptiles") setTilesFailed(true);
    });
    map.on("sourcedata", (event) => {
      if (event.sourceId === "openmaptiles" && event.tile) setTilesFailed(false);
    });

    ARCHIPELAGOS.forEach(({ name, unit, lngLat, anchor, offset }) => {
      const label = document.createElement("div");
      label.className = "pointer-events-none text-center text-[11px] font-bold leading-tight text-[#1e3a5f] [text-shadow:0_0_3px_#fff,0_0_3px_#fff]";
      const unitLine = document.createElement("div");
      unitLine.className = "text-[10px] font-medium";
      unitLine.textContent = `(${unit})`;
      label.append(name, unitLine);
      new maplibregl.Marker({ element: label, anchor, offset }).setLngLat(lngLat).addTo(map);
      label.setAttribute("aria-label", `${name} (${unit})`);
    });
    void loadStyle();
    const attributionTimer = setTimeout(() => {
      map.getContainer().querySelector(".maplibregl-ctrl-attrib.maplibregl-compact")?.classList.remove("maplibregl-compact-show");
    }, ATTRIBUTION_VISIBLE_MS);

    return () => {
      clearTimeout(attributionTimer);
      markersRef.current = [];
      fittedKeyRef.current = null;
      map.remove();
      mapRef.current = null;
    };
  }, [loadStyle]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const current = latest.current.validPoints;

    markersRef.current.forEach(({ marker }) => marker.remove());
    markersRef.current = current.map((p) => {
      const el = document.createElement("button");
      el.type = "button";
      el.title = p.label;
      el.className = markerClass(p.id === latest.current.selectedId);
      el.textContent = p.order ? String(p.order) : "•";
      el.onclick = () => latest.current.onSelect?.(p.id);
      // Trang có onSelect đã hiện nút chỉ đường trong thẻ địa điểm của nó.
      const marker = new maplibregl.Marker({ element: el })
        .setLngLat([p.longitude, p.latitude])
        .setPopup(new maplibregl.Popup({ offset: 16 }).setDOMContent(popupContent(p, !latest.current.onSelect)))
        .addTo(map);
      // MapLibre tự đặt aria-label chung khi gắn ghim, nên đặt tên thật sau đó.
      el.setAttribute("aria-label", p.order ? `${p.order}. ${p.label}` : p.label);
      return { id: p.id, marker };
    });

    if (current.length === 1) {
      map.jumpTo({ center: [current[0].longitude, current[0].latitude], zoom: 12 });
    } else {
      const bounds = new maplibregl.LngLatBounds();
      current.forEach((p) => bounds.extend([p.longitude, p.latitude]));
      const nationwide =
        bounds.isEmpty() ||
        bounds.getNorth() - bounds.getSouth() > NATIONWIDE_SPAN ||
        bounds.getEast() - bounds.getWest() > NATIONWIDE_SPAN;
      if (nationwide) bounds.extend(VIETNAM_BOUNDS);
      map.fitBounds(bounds, {
        padding: nationwide ? 8 : Math.min(56, map.getContainer().clientHeight / 5),
        maxZoom: 13,
        duration: fittedKeyRef.current === null ? 0 : 500,
      });
    }
  }, [pointsKey]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    markersRef.current.forEach(({ id, marker }) => {
      const el = marker.getElement();
      const selected = id === selectedId;
      // Giữ các class định vị mà MapLibre tự thêm.
      const ownClasses = Array.from(el.classList).filter((name) => name.startsWith("maplibregl-"));
      el.className = [markerClass(selected), ...ownClasses].join(" ");
      el.style.zIndex = selected ? "1" : "";
    });
    const pointsChanged = fittedKeyRef.current !== pointsKey;
    fittedKeyRef.current = pointsKey;
    const point = latest.current.validPoints.find((p) => p.id === selectedId);
    if (point && !pointsChanged) {
      map.easeTo({ center: [point.longitude, point.latitude], zoom: Math.max(map.getZoom(), 12), duration: 500 });
    }
  }, [selectedId, pointsKey]);

  useEffect(() => {
    const map = mapRef.current;
    // Khi nền chưa tải xong, sự kiện style.load sẽ vẽ tuyến mới nhất.
    if (map && (map.getSource(ROUTE_LAYERS[0].id) || map.isStyleLoaded())) drawRoute(map, latest.current.route);
  }, [routeKey]);

  const frameClass =
    className ?? `w-full rounded-xl border border-outline-variant bg-surface-container-low ${heightClass}`;

  if (mapFailed) {
    return (
      <div className={`${frameClass} flex items-center justify-center p-6 text-center text-body-sm text-on-surface-variant`}>
        Trình duyệt chưa hỗ trợ hiển thị bản đồ WebGL. Bạn vẫn có thể xem và chỉnh sửa đầy đủ các điểm dừng bên cạnh.
      </div>
    );
  }

  return (
    <div className={`relative overflow-hidden ${frameClass}`}>
      <div ref={containerRef} className="h-full w-full" />
      <button
        type="button"
        onClick={() => mapRef.current?.fitBounds(VIETNAM_BOUNDS, { padding: 8, duration: 500 })}
        className="absolute left-2.5 top-2.5 z-10 min-h-9 rounded-lg border border-outline-variant bg-surface-container-lowest px-3 text-body-sm font-semibold text-on-surface shadow-sm hover:bg-surface-container-low"
      >
        Cả nước
      </button>
      {tilesFailed && (
        <div role="status" className="absolute left-2.5 right-14 top-14 z-10 rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-2 text-body-sm text-on-surface shadow-sm">
          Chưa tải được nền bản đồ. Vị trí các điểm vẫn đúng.{" "}
          <button type="button" onClick={() => void loadStyle()} className="font-semibold text-primary underline">
            Tải lại
          </button>
        </div>
      )}
    </div>
  );
}
