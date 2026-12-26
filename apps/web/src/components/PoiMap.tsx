"use client";

import { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";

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
  routeLines?: GeoJSON.LineString[];
  heightClass?: string;
  className?: string;
}

export function PoiMap({
  points,
  selectedId,
  onSelect,
  routeLines,
  heightClass = "h-[420px]",
  className,
}: PoiMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const [mapFailed, setMapFailed] = useState(false);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    let map: maplibregl.Map;
    try {
      map = new maplibregl.Map({
        container: containerRef.current,
        style: {
          version: 8,
          sources: {
            osm: {
              type: "raster",
              tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
              tileSize: 256,
              attribution: "© OpenStreetMap contributors",
            },
          },
          layers: [{ id: "osm-tiles", type: "raster", source: "osm" }],
        },
        center: [108.2022, 16.0544],
        zoom: 5.5,
      });
      map.addControl(new maplibregl.NavigationControl(), "top-right");
      mapRef.current = map;
    } catch {
      setMapFailed(true);
      return;
    }

    return () => {
      markersRef.current.forEach((m) => m.remove());
      markersRef.current = [];
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    markersRef.current.forEach((m) => m.remove());
    markersRef.current = [];

    const validPoints = points.filter(
      (p) => Number.isFinite(p.latitude) && Number.isFinite(p.longitude)
    );

    validPoints.forEach((p) => {
      const isSelected = p.id === selectedId;
      const el = document.createElement("button");
      el.type = "button";
      el.title = p.label;
      el.className = `flex items-center justify-center rounded-full border-2 border-white font-mono-code text-[11px] font-bold text-white shadow-md transition-transform hover:scale-110 ${
        isSelected
          ? "h-8 w-8 bg-[#EA580C] ring-4 ring-orange-200"
          : "h-7 w-7 bg-[#0EA5E9]"
      }`;
      el.textContent = p.order ? String(p.order) : "•";
      el.onclick = () => onSelect?.(p.id);

      const label = document.createElement("div");
      label.className = "text-[12px] font-semibold text-brand-ink";
      label.textContent = p.label;

      const marker = new maplibregl.Marker({ element: el })
        .setLngLat([p.longitude, p.latitude])
        .setPopup(new maplibregl.Popup({ offset: 16 }).setDOMContent(label))
        .addTo(map);
      markersRef.current.push(marker);
    });

    const updateRouteLayer = () => {
      const sourceId = "tripmind-route-line";
      const geojson: GeoJSON.FeatureCollection<GeoJSON.LineString> = {
        type: "FeatureCollection",
        features: (routeLines ?? []).map((geometry) => ({
          type: "Feature",
          properties: {},
          geometry,
        })),
      };

      const existing = map.getSource(sourceId) as maplibregl.GeoJSONSource | undefined;
      if (existing) {
        existing.setData(geojson);
      } else if (map.isStyleLoaded()) {
        map.addSource(sourceId, { type: "geojson", data: geojson });
        map.addLayer({
          id: sourceId,
          type: "line",
          source: sourceId,
          paint: {
            "line-color": "#0EA5E9",
            "line-width": 4,
            "line-opacity": 0.85,
          },
        });
      }
    };

    if (map.getSource("tripmind-route-line") || map.isStyleLoaded()) {
      updateRouteLayer();
    } else {
      map.once("load", updateRouteLayer);
    }

    if (validPoints.length === 1) {
      map.flyTo({ center: [validPoints[0].longitude, validPoints[0].latitude], zoom: 12 });
    } else if (validPoints.length > 1) {
      const bounds = new maplibregl.LngLatBounds();
      validPoints.forEach((p) => bounds.extend([p.longitude, p.latitude]));
      routeLines?.forEach((line) => line.coordinates.forEach(([lng, lat]) => bounds.extend([lng, lat])));
      map.fitBounds(bounds, { padding: 56, maxZoom: 13, duration: 500 });
    }
    return () => { map.off("load", updateRouteLayer); };
  }, [points, selectedId, onSelect, routeLines]);

  if (mapFailed) {
    return (
      <div
        className={
          className ??
          `w-full overflow-hidden rounded-xl border border-outline-variant bg-surface-container-low ${heightClass} flex items-center justify-center p-6 text-center text-body-sm text-on-surface-variant`
        }
      >
        Trình duyệt chưa hỗ trợ hiển thị bản đồ WebGL. Bạn vẫn có thể xem và chỉnh sửa đầy đủ các điểm dừng bên cạnh.
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className={
        className ??
        `w-full overflow-hidden rounded-xl border border-outline-variant bg-surface-container-low ${heightClass}`
      }
    />
  );
}
