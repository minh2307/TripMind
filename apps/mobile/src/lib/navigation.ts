/** Links that hand a place over to a map app for turn-by-turn directions. Pure, so `node --test` can load it. */

export interface NavPlace {
  label: string;
  latitude: number;
  longitude: number;
}

export interface NavLink {
  app: string;
  url: string;
}

const coords = (place: NavPlace) => `${place.latitude},${place.longitude}`;

/** Directions from where the traveler is now. A missing app falls back to its website. */
export function navigationLinks(place: NavPlace, os: string): NavLink[] {
  const target = encodeURIComponent(coords(place));
  const links = [
    { app: "Google Maps", url: `https://www.google.com/maps/dir/?api=1&destination=${target}` },
    { app: "Waze", url: `https://waze.com/ul?ll=${target}&navigate=yes` },
  ];
  if (os === "android") {
    // Android shows every installed app that understands geo: links.
    const label = encodeURIComponent(place.label.replace(/[()]/g, " ").trim());
    links.push({ app: "App khác", url: `geo:0,0?q=${target}(${label})` });
  } else {
    links.splice(1, 0, { app: "Apple Maps", url: `https://maps.apple.com/directions?destination=${target}` });
  }
  return links;
}

// Google Maps in a phone browser accepts three stops before the destination.
const STOPS_PER_LEG = 4;

/** Google Maps legs that visit one day's places in order. */
export function dayRouteLegs(places: NavPlace[]): { label: string; url: string }[] {
  if (places.length < 2) return [];
  const legs: { label: string; url: string }[] = [];
  for (let start = 0; start < places.length; start += STOPS_PER_LEG) {
    const leg = places.slice(start, start + STOPS_PER_LEG);
    const waypoints = leg.slice(0, -1).map(coords).join("|");
    const last = start + leg.length;
    legs.push({
      label:
        places.length <= STOPS_PER_LEG
          ? "Đi cả ngày bằng Google Maps"
          : `Google Maps: điểm ${leg.length === 1 ? last : `${start + 1}–${last}`} trong ngày`,
      url:
        `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(coords(leg[leg.length - 1]))}` +
        (waypoints ? `&waypoints=${encodeURIComponent(waypoints)}` : ""),
    });
  }
  return legs;
}
