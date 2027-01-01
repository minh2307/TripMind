"use client";

import { useEffect, useState } from "react";
import { dayRouteLegs, hasCoordinates, isAndroid, navigationLinks, type NavPlace } from "@/lib/navigation";

const LINK_CLASS =
  "inline-flex min-h-9 items-center rounded-lg border border-outline-variant bg-surface-container-lowest px-3 text-body-sm font-medium text-primary hover:bg-surface-container-low";

export function NavigationLinks({ place }: { place: NavPlace }) {
  const [android, setAndroid] = useState(false);
  useEffect(() => setAndroid(isAndroid()), []);
  if (!hasCoordinates(place)) return null;

  return (
    <details className="text-body-sm">
      <summary
        aria-label={`Chỉ đường đến ${place.label}`}
        className="inline-flex min-h-9 cursor-pointer list-none items-center gap-1 font-semibold text-primary [&::-webkit-details-marker]:hidden"
      >
        <span aria-hidden="true" className="material-symbols-outlined text-[18px]">directions</span>
        Chỉ đường
      </summary>
      <div className="flex flex-wrap gap-2 pt-1">
        {navigationLinks(place, android).map(({ app, href }) => (
          <a key={app} href={href} target={href.startsWith("http") ? "_blank" : undefined} rel="noopener noreferrer" className={LINK_CLASS}>
            {app}
          </a>
        ))}
      </div>
    </details>
  );
}

export function DayRouteLinks({ places }: { places: NavPlace[] }) {
  const legs = dayRouteLegs(places.filter(hasCoordinates));
  if (legs.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-2 pb-2">
      {legs.map((leg) => (
        <a key={leg.first} href={leg.href} target="_blank" rel="noopener noreferrer" className={LINK_CLASS}>
          <span aria-hidden="true" className="material-symbols-outlined mr-1 text-[18px]">directions</span>
          {legs.length === 1
            ? "Đi cả ngày bằng Google Maps"
            : leg.first === leg.last
              ? `Google Maps: điểm ${leg.first}`
              : `Google Maps: điểm ${leg.first}–${leg.last}`}
        </a>
      ))}
    </div>
  );
}
