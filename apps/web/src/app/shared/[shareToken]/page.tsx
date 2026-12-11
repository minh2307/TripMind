"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Clock, MapPin, ShieldAlert, ShieldCheck } from "lucide-react";
import { ApiError, apiFetch, RouteSegment, TripStop } from "@/lib/api";
import { PoiMap } from "@/components/PoiMap";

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
  // Live Guide fields fallback
  version?: number;
  active_stops_json?: {
    destination_id: string;
    canonical_name: string;
    category?: string;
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
  const [gone, setGone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const res = await apiFetch<SharedTripPayload>(
          `/api/v1/demo/shared-trips/${shareToken}`,
          { token: null }
        );
        setData(res);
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
        } catch (liveErr) {
          if (liveErr instanceof ApiError && liveErr.status === 410) {
            setGone(true);
          } else {
            setError("Liên kết chia sẻ không tồn tại hoặc đã bị thu hồi.");
          }
        }
      }
    }
    void load();
  }, [shareToken]);

  if (gone) {
    return (
      <div className="mx-auto max-w-lg rounded-2xl border border-amber-200 bg-amber-50 p-8 text-center">
        <ShieldAlert className="mx-auto h-8 w-8 text-amber-600" />
        <h1 className="mt-3 text-xl font-bold text-amber-950">Liên kết đã hết hạn (410 Gone)</h1>
        <p className="mt-1 text-sm text-amber-800">
          Liên kết chia sẻ này đã hết hạn sử dụng hoặc bị chủ chuyến đi thu hồi.
        </p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="mx-auto max-w-lg rounded-2xl border border-brand-border bg-white p-8 text-center">
        <ShieldAlert className="mx-auto h-8 w-8 text-slate-400" />
        <h1 className="mt-3 text-lg font-bold text-brand-ink">Không tìm thấy lịch trình</h1>
        <p className="mt-1 text-sm text-slate-600">{error}</p>
      </div>
    );
  }

  if (!data) {
    return <p className="py-10 text-center text-sm text-slate-500">Đang tải lịch trình...</p>;
  }

  const stops = data.itinerary?.stops || [];
  const liveStops = data.active_stops_json || [];

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div className="rounded-2xl border border-brand-border bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-3 py-1 text-xs font-semibold text-brand-deep">
            <ShieldCheck className="h-3.5 w-3.5 text-brand-primary" />
            Chế độ chỉ xem (Read-Only)
          </span>
          {data.version && (
            <span className="font-mono-code rounded bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
              Live v{data.version}
            </span>
          )}
        </div>
        <h1 className="mt-3 text-2xl font-bold text-brand-ink">{data.title}</h1>
        {data.start_date && (
          <p className="font-mono-code mt-1 text-xs text-slate-500">
            {data.start_date} → {data.end_date} • {data.transport_mode}
          </p>
        )}

        {data.pickup_pin_label && (
          <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
            <div className="flex items-center gap-1.5 font-bold">
              <MapPin className="h-4 w-4 text-brand-accent" />
              Ghim cổng đón: {data.pickup_pin_label}
            </div>
            {data.meeting_time_text && (
              <div className="mt-1 flex items-center gap-1.5 text-xs">
                <Clock className="h-3.5 w-3.5" />
                Giờ tập trung: {data.meeting_time_text}
              </div>
            )}
          </div>
        )}
      </div>

      {stops.length > 0 && (
        <PoiMap
          points={stops.map((s, idx) => ({
            id: s.destination_id,
            label: s.canonical_name,
            latitude: s.latitude,
            longitude: s.longitude,
            order: idx + 1,
          }))}
          showRouteLine={stops.length >= 2}
          heightClass="h-[300px]"
        />
      )}

      <div className="rounded-2xl border border-brand-border bg-white p-5 shadow-sm">
        <h2 className="text-base font-bold text-brand-ink">Danh sách điểm dừng</h2>
        <div className="mt-3 space-y-2.5">
          {stops.length > 0
            ? stops.map((s, idx) => (
                <div
                  key={`${s.destination_id}-${idx}`}
                  className="rounded-xl border border-brand-border bg-brand-subtle p-3"
                >
                  <div className="font-bold text-brand-ink">
                    #{idx + 1} {s.canonical_name}
                  </div>
                  <div className="font-mono-code mt-0.5 text-xs text-slate-500">
                    {s.category} • Tỉnh {s.province_code}
                    {s.planned_time ? ` • ${s.planned_time}` : ""}
                  </div>
                </div>
              ))
            : liveStops.map((s, idx) => (
                <div
                  key={`${s.destination_id}-${idx}`}
                  className="rounded-xl border border-brand-border bg-brand-subtle p-3"
                >
                  <div className="font-bold text-brand-ink">
                    #{idx + 1} {s.canonical_name}
                  </div>
                  <div className="text-xs text-slate-500">
                    {s.time_slot || ""} {s.note ? `• ${s.note}` : ""}
                  </div>
                </div>
              ))}
        </div>
      </div>
    </div>
  );
}
