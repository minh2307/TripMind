"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import {
  ApiError,
  apiFetch,
  DailyWeatherResponse,
  loadOfflineTrip,
  RouteSegment,
  saveOfflineTrip,
  TripStop,
} from "@/lib/api";
import { PoiMap } from "@/components/PoiMap";
import { DailyWeatherStrip } from "@/components/WeatherStrip";

interface SharedTripPayload {
  title: string;
  start_date?: string;
  end_date?: string;
  transport_mode?: string;
  read_only: boolean;
  itinerary?: {
    stops?: TripStop[];
    route_segments?: RouteSegment[];
    total_distance_km?: number;
    total_duration_minutes?: number;
  };
  version?: number;
  active_stops_json?: {
    destination_id: string;
    canonical_name: string;
    category?: string;
    latitude?: number;
    longitude?: number;
    province_code?: string;
    data_quality_score?: number;
    time_slot?: string;
    note?: string;
  }[];
  pickup_pin_lat?: number | null;
  pickup_pin_lng?: number | null;
  pickup_pin_label?: string | null;
  meeting_time_text?: string | null;
}

export default function SharedTripPage() {
  const params = useParams<{ shareToken: string }>();
  const shareToken = params.shareToken;

  const [data, setData] = useState<SharedTripPayload | null>(null);
  const [weather, setWeather] = useState<DailyWeatherResponse | null>(null);
  const [gone, setGone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [offlineSaved, setOfflineSaved] = useState(false);

  useEffect(() => {
    async function load() {
      let loaded = false;
      try {
        const res = await apiFetch<SharedTripPayload>(
          `/api/v1/demo/shared-trips/${shareToken}`,
          { token: null }
        );
        setData(res);
        loaded = true;
      } catch (err) {
        if (err instanceof ApiError && err.status === 410) {
          setGone(true);
          return;
        }
        try {
          const live = await apiFetch<SharedTripPayload>(
            `/api/v1/guide/live-shared/${shareToken}`,
            { token: null }
          );
          setData(live);
          loaded = true;
        } catch (liveErr) {
          if (liveErr instanceof ApiError && liveErr.status === 410) {
            setGone(true);
            return;
          }
          const offline = loadOfflineTrip<SharedTripPayload & { weather?: DailyWeatherResponse | null }>(
            `shared_${shareToken}`
          );
          if (offline) {
            setData(offline.data);
            if (offline.data.weather) setWeather(offline.data.weather);
            setOfflineSaved(true);
            return;
          }
          setError("Liên kết chia sẻ không tồn tại hoặc đã bị thu hồi.");
        }
      }
      if (loaded) {
        apiFetch<DailyWeatherResponse>(`/api/v1/shared/${shareToken}/weather`, { token: null })
          .then((w) => setWeather(w))
          .catch(() => {});
      }
    }
    void load();
  }, [shareToken]);

  if (gone) {
    return (
      <div className="max-w-md mx-auto my-12 rounded-2xl border border-tertiary bg-tertiary-fixed/50 p-8 text-center">
        <span className="material-symbols-outlined text-4xl text-tertiary">link_off</span>
        <h1 className="mt-3 font-headline-sm text-on-surface">Liên kết đã hết hạn (410 Gone)</h1>
        <p className="mt-1 text-body-md text-on-surface-variant">
          Liên kết chia sẻ này đã hết hạn sử dụng hoặc bị chủ chuyến đi thu hồi.
        </p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="max-w-md mx-auto my-12 rounded-2xl border border-outline-variant bg-surface-container-lowest p-8 text-center">
        <span className="material-symbols-outlined text-4xl text-outline">error_outline</span>
        <h1 className="mt-3 font-headline-sm text-on-surface">Không tìm thấy lịch trình</h1>
        <p className="mt-1 text-body-md text-on-surface-variant">{error}</p>
      </div>
    );
  }

  if (!data) {
    return <p className="py-12 text-center text-body-md text-on-surface-variant">Đang tải...</p>;
  }

  const stops = data.itinerary?.stops || [];
  const liveStops = data.active_stops_json || [];
  const mapPoints =
    stops.length > 0
      ? stops.map((s, idx) => ({
          id: s.destination_id,
          label: s.canonical_name,
          latitude: s.latitude,
          longitude: s.longitude,
          order: idx + 1,
        }))
      : liveStops
          .filter((s) => typeof s.latitude === "number" && typeof s.longitude === "number")
          .map((s, idx) => ({
            id: s.destination_id,
            label: s.canonical_name,
            latitude: s.latitude as number,
            longitude: s.longitude as number,
            order: idx + 1,
          }));

  return (
    <div className="w-full max-w-[440px] mx-auto bg-surface min-h-[calc(100vh-4rem)] flex flex-col border-x border-outline-variant">
      {/* Live Status Bar */}
      <div className="bg-surface-container-lowest border-b border-outline-variant px-4 h-12 flex items-center justify-between">
        <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-secondary-fixed">
          <span className="relative flex h-2 w-2">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-primary opacity-75" />
            <span className="relative inline-flex rounded-full h-2 w-2 bg-primary" />
          </span>
          <span className="font-mono-sm text-on-secondary-fixed-variant">
            {data.version ? `Live v${data.version}` : "Read-Only ShareLink"}
          </span>
        </div>
        <Link href="/explore" className="font-body-sm text-primary hover:underline">
          Khám phá
        </Link>
      </div>

      {/* Main Mobile Content */}
      <div className="flex-1 px-4 pt-5 pb-24 space-y-4">
        <section className="space-y-2.5">
          <h1 className="font-headline-lg-mobile text-on-surface">{data.title}</h1>
          {data.start_date && (
            <p className="font-mono-sm text-on-surface-variant">
              {data.start_date} → {data.end_date} • {data.transport_mode}
            </p>
          )}
        </section>

        <DailyWeatherStrip weather={weather} compact />

        {/* Pinned Logistics */}
        {data.pickup_pin_label && (
          <div className="bg-surface-container-lowest border border-primary-fixed rounded-xl p-4 space-y-1.5">
            <div className="flex items-center gap-1.5 text-primary font-body-sm font-semibold">
              <span className="material-symbols-outlined text-[16px]">location_on</span>
              <span>
                Điểm đón xe: {data.pickup_pin_label}{" "}
                {data.meeting_time_text ? `• ${data.meeting_time_text}` : ""}
              </span>
            </div>
            {data.pickup_pin_lat && data.pickup_pin_lng && (
              <p className="font-mono-md text-on-surface-variant pl-5">
                {data.pickup_pin_lat.toFixed(4)}° N, {data.pickup_pin_lng.toFixed(4)}° E
              </p>
            )}
          </div>
        )}

        {mapPoints.length > 0 && (
          <PoiMap
            points={mapPoints}
            showRouteLine={mapPoints.length >= 2}
            heightClass="h-[220px]"
          />
        )}

        {/* Vertical Timeline */}
        <section className="pt-1">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-headline-sm text-on-surface">Lịch trình chi tiết</h2>
            <span className="font-mono-sm text-on-surface-variant">
              {stops.length || liveStops.length} điểm dừng
            </span>
          </div>

          <div className="relative pl-5 space-y-3">
            <div className="absolute left-[7px] top-3 bottom-3 w-px bg-outline-variant" />
            {stops.length > 0
              ? stops.map((s, idx) => (
                  <div key={`${s.destination_id}-${idx}`} className="relative">
                    <div className="absolute -left-5 top-4 w-3.5 h-3.5 rounded-full bg-primary-container border-2 border-surface-container-lowest" />
                    <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono-md text-primary font-semibold">
                          {s.planned_time || "09:00"} • Stop {String(idx + 1).padStart(2, "0")}
                        </span>
                        <span className="px-2 py-0.5 rounded-full bg-secondary-fixed/50 border border-primary-fixed font-mono-sm text-on-secondary-fixed-variant">
                          DQ {s.data_quality_score}/100
                        </span>
                      </div>
                      <h3 className="font-headline-sm text-on-surface">{s.canonical_name}</h3>
                      <p className="font-mono-sm text-on-surface-variant">
                        {s.category} • Tỉnh {s.province_code}
                      </p>
                    </div>
                  </div>
                ))
              : liveStops.map((s, idx) => (
                  <div key={`${s.destination_id}-${idx}`} className="relative">
                    <div className="absolute -left-5 top-4 w-3.5 h-3.5 rounded-full bg-primary-container border-2 border-surface-container-lowest" />
                    <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4 space-y-1.5">
                      <span className="font-mono-md text-primary font-semibold">
                        {s.time_slot || "Live"} • Stop {String(idx + 1).padStart(2, "0")}
                      </span>
                      <h3 className="font-headline-sm text-on-surface">{s.canonical_name}</h3>
                      {s.note && <p className="text-body-sm text-on-surface-variant">{s.note}</p>}
                    </div>
                  </div>
                ))}
          </div>
        </section>
      </div>

      {/* Sticky Bottom Utility Bar (64px) */}
      <footer className="sticky bottom-0 z-40 h-16 bg-surface-container-lowest border-t border-outline-variant px-4 flex items-center justify-between gap-3">
        <label className="inline-flex items-center gap-2 cursor-pointer select-none">
          <button
            type="button"
            role="switch"
            aria-checked={offlineSaved}
            onClick={() => {
              const next = !offlineSaved;
              setOfflineSaved(next);
              if (next) saveOfflineTrip(`shared_${shareToken}`, { ...data, weather });
            }}
            className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors ${
              offlineSaved ? "bg-primary-container" : "bg-outline-variant"
            }`}
          >
            <span
              className={`inline-block h-4 w-4 transform rounded-full bg-surface-container-lowest transition-transform ${
                offlineSaved ? "translate-x-4" : "translate-x-0.5"
              }`}
            />
          </button>
          <span className="font-body-sm text-on-surface">
            {offlineSaved ? "Đã lưu Offline" : "Lưu xem Offline"}
          </span>
        </label>

        <Link
          href="/trips"
          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-tertiary-container text-on-tertiary font-body-md font-semibold hover:bg-tertiary transition-colors shrink-0"
        >
          Tạo tuyến tương tự
        </Link>
      </footer>
    </div>
  );
}
