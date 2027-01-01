import type maplibregl from "maplibre-gl";

export const MAP_STYLE_URL = "https://tiles.openfreemap.org/styles/liberty";

/** Khung nhìn cả nước, gồm cả quần đảo Hoàng Sa và Trường Sa. */
export const VIETNAM_BOUNDS: [[number, number], [number, number]] = [[102, 6.6], [116.6, 23.6]];

export const ARCHIPELAGOS = [
  // Nhãn nằm bên phải vị trí đảo để ghim ở đất liền không che khi xem cả nước.
  { name: "Quần đảo Hoàng Sa", unit: "TP. Đà Nẵng, Việt Nam", lngLat: [112.2, 16.2], anchor: "left", offset: [0, -12] },
  { name: "Quần đảo Trường Sa", unit: "Tỉnh Khánh Hòa, Việt Nam", lngLat: [114, 9.7], anchor: "center", offset: [0, 0] },
] satisfies {
  name: string;
  unit: string;
  lngLat: [number, number];
  anchor: maplibregl.PositionAnchor;
  offset: [number, number];
}[];

/** Trên bản đồ nhỏ, dòng ghi nguồn hiện lúc đầu rồi thu về nút "i" để không che nhãn đảo. */
export const ATTRIBUTION_VISIBLE_MS = 4000;

/** Toạ độ đối chiếu với Wikidata (02/01/2027). */
const ISLANDS: [name: string, latitude: number, longitude: number][] = [
  ["Đảo Hoàng Sa", 16.537, 111.607],
  ["Đảo Phú Lâm", 16.834, 112.338],
  ["Đảo Linh Côn", 16.667, 112.733],
  ["Đảo Tri Tôn", 15.783, 111.2],
  ["Đảo Bạch Quy", 16.056, 111.762],
  ["Đá Bắc", 17.082, 111.55],
  ["Đá Bông Bay", 16.05, 112.55],
  ["Đảo Trường Sa Lớn", 8.645, 111.92],
  ["Đảo Song Tử Tây", 11.433, 114.333],
  ["Đảo Nam Yết", 10.182, 114.36],
  ["Đảo Ba Bình", 10.375, 114.367],
  ["Đảo Thị Tứ", 11.052, 114.283],
  ["Đảo Phan Vinh", 8.968, 113.698],
  ["Đảo An Bang", 7.883, 112.933],
];

const box = (west: number, south: number, east: number, north: number) => [
  [[west, south], [east, south], [east, north], [west, north], [west, south]],
];

/** Vùng hai quần đảo: bỏ nhãn và ranh giới của nguồn bản đồ, chỉ dùng tên Việt Nam ở trên. */
const ARCHIPELAGO_AREA = {
  type: "MultiPolygon",
  coordinates: [box(110.9, 15.4, 113.3, 17.5), box(111.3, 6.5, 116.6, 12)],
};

const VIETNAMESE_NAME = ["coalesce", ["get", "name:vi"], ["get", "name:latin"], ["get", "name"]];

/** Đổi nhãn nền bản đồ sang tiếng Việt và ghi đúng tên các đảo của Việt Nam. */
export function toVietnameseStyle(style: maplibregl.StyleSpecification): maplibregl.StyleSpecification {
  const layers = style.layers.map((layer) => {
    if (!("source-layer" in layer) || (layer.type !== "symbol" && layer["source-layer"] !== "boundary")) return layer;
    const outside = ["!", ["within", ARCHIPELAGO_AREA]];
    const filter = layer.filter ? ["all", layer.filter, outside] : outside;
    if (layer.type !== "symbol") return { ...layer, filter } as maplibregl.LayerSpecification;
    const textField = layer.layout?.["text-field"];
    return {
      ...layer,
      filter,
      layout: JSON.stringify(textField ?? "").includes('"name')
        ? { ...layer.layout, "text-field": VIETNAMESE_NAME }
        : layer.layout,
    } as maplibregl.SymbolLayerSpecification;
  });

  return {
    ...style,
    sources: {
      ...style.sources,
      "vietnam-islands": {
        type: "geojson",
        data: {
          type: "FeatureCollection",
          features: ISLANDS.map(([name, latitude, longitude]) => ({
            type: "Feature",
            properties: { name },
            geometry: { type: "Point", coordinates: [longitude, latitude] },
          })),
        },
      },
    },
    layers: [
      ...layers,
      {
        id: "vietnam-islands",
        type: "symbol",
        source: "vietnam-islands",
        minzoom: 6,
        layout: {
          "text-field": ["concat", "• ", ["get", "name"]],
          "text-font": ["Noto Sans Regular"],
          "text-size": 12,
        },
        paint: { "text-color": "#1e3a5f", "text-halo-color": "#ffffff", "text-halo-width": 1.2 },
      },
    ],
  };
}
