import type { RouteSegment } from "./api";

export interface NavPlace {
  label: string;
  latitude: number;
  longitude: number;
}

export interface NavLink {
  app: string;
  href: string;
}

const coords = (place: NavPlace) => `${place.latitude},${place.longitude}`;

export const hasCoordinates = (place: { latitude?: number | null; longitude?: number | null }) =>
  Number.isFinite(place.latitude) && Number.isFinite(place.longitude);

export const isAndroid = () => typeof navigator !== "undefined" && /Android/i.test(navigator.userAgent);

/** Link chỉ đường từ vị trí hiện tại của người dùng; máy có app thì mở app, không thì mở web. */
export function navigationLinks(place: NavPlace, android = false): NavLink[] {
  const target = encodeURIComponent(coords(place));
  const links = [
    { app: "Google Maps", href: `https://www.google.com/maps/dir/?api=1&destination=${target}` },
    { app: "Apple Maps", href: `https://maps.apple.com/directions?destination=${target}` },
    { app: "Waze", href: `https://waze.com/ul?ll=${target}&navigate=yes` },
  ];
  if (android) {
    // geo: chỉ Android hiểu; hệ thống hỏi người dùng muốn mở bằng app bản đồ nào.
    const label = encodeURIComponent(place.label.replace(/[()]/g, " ").trim());
    links.push({ app: "App khác", href: `geo:0,0?q=${target}(${label})` });
  }
  return links;
}

// Google Maps trên trình duyệt điện thoại chỉ nhận 3 điểm ghé trước điểm đến.
const STOPS_PER_LEG = 4;

/** Các chặng Google Maps đi lần lượt qua những điểm của một ngày. */
export function dayRouteLegs(places: NavPlace[]): { first: number; last: number; href: string }[] {
  if (places.length < 2) return [];
  const legs = [];
  for (let start = 0; start < places.length; start += STOPS_PER_LEG) {
    const leg = places.slice(start, start + STOPS_PER_LEG);
    const waypoints = leg.slice(0, -1).map(coords).join("|");
    legs.push({
      first: start + 1,
      last: start + leg.length,
      href:
        `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(coords(leg[leg.length - 1]))}` +
        (waypoints ? `&waypoints=${encodeURIComponent(waypoints)}` : ""),
    });
  }
  return legs;
}

export interface MapRoute {
  road: GeoJSON.LineString[];
  straight: GeoJSON.LineString[];
}

/** Nối các điểm cùng ngày: theo đường thật nếu có, không thì bằng đường thẳng chỉ thứ tự đi. */
export function routeOnMap(
  stops: { latitude?: number; longitude?: number; day_number?: number }[],
  segments: RouteSegment[] = [],
): MapRoute {
  const route: MapRoute = { road: [], straight: [] };
  stops.slice(1).forEach((stop, index) => {
    const previous = stops[index];
    const segment = segments[index];
    if (segment?.routing_engine === "valhalla" && segment.geometry) {
      route.road.push(segment.geometry);
    } else if (
      (previous.day_number || 1) === (stop.day_number || 1) && hasCoordinates(previous) && hasCoordinates(stop)
    ) {
      route.straight.push({
        type: "LineString",
        coordinates: [[previous.longitude!, previous.latitude!], [stop.longitude!, stop.latitude!]],
      });
    }
  });
  return route;
}
