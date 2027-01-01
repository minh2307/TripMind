"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import {
  ApiError,
  apiFetch,
  DailyWeatherResponse,
  formatDate,
  formatTransportMode,
  installOfflineViewer,
  loadOfflineTrip,
  offlineShareId,
  RouteSegment,
  saveOfflineTrip,
  TripStop,
} from "@/lib/api";
import { PoiMap } from "@/components/PoiMap";
import { DayRouteLinks, NavigationLinks } from "@/components/NavigationLinks";
import { routeOnMap } from "@/lib/navigation";
import { LivePartnerLinks } from "@/components/LivePartnerLinks";
import { DailyWeatherStrip } from "@/components/WeatherStrip";

const CATEGORY_LABELS: Record<string, string> = {
  BEACH: "Biển",
  MOUNTAIN: "Núi",
  CULTURE: "Văn hóa",
  FOOD: "Ẩm thực",
  ENTERTAINMENT: "Giải trí",
};

interface SharedTripPayload {
  id?: string;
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
  checklist_json?: { label: string; done: boolean }[];
  meeting_reminder_text?: string | null;
  meeting_reminder_at?: string | null;
  expires_at?: string | null;
  share_expires_at?: string | null;
}

interface OfflineShare {
  title: string;
  dates: string;
  meeting: string;
  stops: string[];
  expiresAt: number;
  live: boolean;
}

function publicText(text: string, token: string) {
  // Only public display labels are persisted. Drop incidental contact and credential text.
  return text.replaceAll(token, "[ẩn]")
    .replace(/\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/gi, "[ẩn]")
    .replace(/(?:\+?84|\b0)(?:[\s.-]?\d){8,10}\b/g, "[ẩn]")
    .replace(/\b(?:\d{1,3}\.){3}\d{1,3}\b/g, "[ẩn]")
    .replace(/\b(?:Bearer\s+|tm_live_|tm_test_|sk-)[\w.-]{8,}|\beyJ[\w-]*\.eyJ[\w-]*\.[\w-]+/gi, "[ẩn]");
}

export default function SharedTripPage() {
  const params = useParams<{ shareToken: string }>();
  const shareToken = params.shareToken;

  const [data, setData] = useState<SharedTripPayload | null>(null);
  const [weather, setWeather] = useState<DailyWeatherResponse | null>(null);
  const [gone, setGone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<{ data: OfflineShare; savedAt: string } | null>(null);
  const [usingSnapshot, setUsingSnapshot] = useState(false);
  const [savingOffline, setSavingOffline] = useState(false);
  const [offlineError, setOfflineError] = useState<string | null>(null);
  const [liveWarning, setLiveWarning] = useState(false);
  const [partnerStopId, setPartnerStopId] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setData(null);
      setWeather(null);
      setSnapshot(null);
      setUsingSnapshot(false);
      setError(null);
      setGone(false);
      setOfflineError(null);
      let id: string | undefined;
      let local: { data: OfflineShare; savedAt: string } | null = null;
      try {
        window.localStorage.removeItem(`tripmind_offline_trip_shared_${shareToken}`);
        id = await offlineShareId(shareToken);
        local = loadOfflineTrip<OfflineShare>(id);
        if (!(local && local.data.expiresAt > Date.now())) local = null;
      } catch {
        // Online viewing works even when browser storage is blocked.
      }
      if (controller.signal.aborted) return;
      const options = { token: null, cache: "no-store", signal: controller.signal } as const;
      const token = encodeURIComponent(shareToken);
      let standardNotFound = false;
      try {
        const res = await apiFetch<SharedTripPayload>(`/api/v1/demo/shared-trips/${token}`, options)
          .catch((err: unknown) => {
            if (!(err instanceof ApiError && err.status === 404)) throw err;
            standardNotFound = true;
            return apiFetch<SharedTripPayload>(`/api/v1/guide/live-shared/${token}`, options);
          });
        if (controller.signal.aborted) return;
        setData(res);
        setSnapshot(local);
        apiFetch<DailyWeatherResponse>(`/api/v1/shared/${token}/weather`, options)
          .then((w) => { if (!controller.signal.aborted) setWeather(w); })
          .catch(() => {});
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof TypeError && local && (!standardNotFound || local.data.live)) {
          setSnapshot(local);
          setUsingSnapshot(true);
        } else if (err instanceof ApiError && [404, 410].includes(err.status)) {
          try { if (id) window.localStorage.removeItem(`tripmind_offline_trip_${id}`); } catch {}
          if (err.status === 410) setGone(true);
          else setError("Liên kết chia sẻ không tồn tại hoặc đã bị thu hồi.");
        } else {
          setError("Không thể tải lịch trình. Kiểm tra kết nối và thử lại.");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [shareToken]);

  const liveVersion = data?.version;
  useEffect(() => {
    if (!liveVersion) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const update = await apiFetch<SharedTripPayload>(
          `/api/v1/guide/live-shared/${encodeURIComponent(shareToken)}?since_version=${liveVersion}`,
          { token: null, cache: "no-store", signal: controller.signal },
        );
        if (controller.signal.aborted) return;
        setLiveWarning(false);
        if (update.version && update.version > (liveVersion ?? 0)) {
          setData(update);
          return;
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof ApiError && [404, 410].includes(err.status)) {
          setData(null);
          if (err.status === 410) setGone(true);
          else setError("Liên kết chia sẻ không tồn tại hoặc đã bị thu hồi.");
          void offlineShareId(shareToken)
            .then((id) => window.localStorage.removeItem(`tripmind_offline_trip_${id}`))
            .catch(() => {});
          return;
        }
        setLiveWarning(!(err instanceof ApiError && err.status === 304));
      }
      timer = setTimeout(poll, 2000);
    }
    setLiveWarning(false);
    timer = setTimeout(poll, 2000);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [shareToken, liveVersion]);

  async function saveSnapshot() {
    if (!data || savingOffline) return;
    setSavingOffline(true);
    setOfflineError(null);
    try {
      await installOfflineViewer("/shared/");
      const id = await offlineShareId(shareToken);
      const stops = data.itinerary?.stops ?? data.active_stops_json ?? [];
      const serverExpiry = Date.parse(data.expires_at ?? data.share_expires_at ?? "");
      const summary: OfflineShare = {
        title: publicText(data.title, shareToken),
        dates: data.start_date && data.end_date
          ? `${formatDate(data.start_date)} → ${formatDate(data.end_date)} • ${formatTransportMode(data.transport_mode ?? "")}` : "",
        meeting: publicText([
          data.pickup_pin_label,
          data.pickup_pin_lat != null && data.pickup_pin_lng != null
            ? `${data.pickup_pin_lat.toFixed(4)}° N, ${data.pickup_pin_lng.toFixed(4)}° E` : null,
          data.meeting_time_text,
        ].filter(Boolean).join(" • "), shareToken),
        stops: stops.map((stop) => publicText([
          "planned_time" in stop ? stop.planned_time : ("time_slot" in stop ? stop.time_slot : null),
          stop.canonical_name,
        ].filter(Boolean).join(" • "), shareToken)),
        // shortcut: 24-hour snapshot when older API responses omit expiry, use server expiry when available.
        expiresAt: Math.min(Date.now() + 86_400_000, Number.isFinite(serverExpiry) ? serverExpiry : Infinity),
        live: Boolean(data.version),
      };
      saveOfflineTrip(id, summary);
      setSnapshot(loadOfflineTrip<OfflineShare>(id));
    } catch {
      setOfflineError("Không thể lưu lịch trình trên trình duyệt này.");
    } finally {
      setSavingOffline(false);
    }
  }

  if (gone) {
    return (
      <div className="max-w-md mx-auto my-12 rounded-2xl border border-tertiary bg-tertiary-fixed/50 p-8 text-center">
        <span className="material-symbols-outlined text-4xl text-tertiary">link_off</span>
        <h1 className="mt-3 font-headline-sm text-headline-sm text-on-surface">Liên kết đã hết hạn</h1>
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
        <h1 className="mt-3 font-headline-sm text-headline-sm text-on-surface">Không tìm thấy lịch trình</h1>
        <p className="mt-1 text-body-md text-on-surface-variant">{error}</p>
      </div>
    );
  }

  if (usingSnapshot && snapshot) {
    return (
      <main className="mx-auto max-w-xl space-y-4 p-6">
        <h1 className="font-headline-sm text-headline-sm">{snapshot.data.title}</h1>
        <p role="status">Bản đã lưu lúc {new Date(snapshot.savedAt).toLocaleString("vi-VN")}. Kết nối lại để kiểm tra cập nhật.</p>
        {snapshot.data.dates && <p>{snapshot.data.dates}</p>}
        {snapshot.data.meeting && <p>{snapshot.data.meeting}</p>}
        <ol className="list-decimal pl-5">
          {snapshot.data.stops.map((stop, index) => <li key={index}>{stop}</li>)}
        </ol>
      </main>
    );
  }

  if (!data) {
    return <p className="py-12 text-center text-body-md text-on-surface-variant">Đang tải...</p>;
  }

  const stops = data.itinerary?.stops || [];
  const liveStops = data.active_stops_json || [];
  const partnerStop = liveStops.find((stop) => stop.destination_id === partnerStopId) ?? liveStops[0];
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
            {data.version ? "Cập nhật trực tiếp" : "Lịch trình chia sẻ"}
          </span>
        </div>
        <Link href="/explore" className="font-body-sm text-primary hover:underline">
          Khám phá
        </Link>
      </div>

      {/* Main Mobile Content */}
      <div className="flex-1 px-4 pt-5 pb-24 space-y-4">
        {liveWarning && <p role="status" className="text-body-sm text-error">Tạm mất kết nối cập nhật lịch trình.</p>}
        <section className="space-y-2.5">
          <h1 className="font-headline-lg-mobile text-headline-lg-mobile text-on-surface">{data.title}</h1>
          {data.start_date && (
            <p className="font-mono-sm text-on-surface-variant">
              {formatDate(data.start_date)} → {formatDate(data.end_date)} • {formatTransportMode(data.transport_mode ?? "")}
            </p>
          )}
        </section>

        <DailyWeatherStrip weather={weather} compact />

        {/* Pinned Logistics */}
        {(data.pickup_pin_label || data.meeting_time_text || (data.pickup_pin_lat != null && data.pickup_pin_lng != null)) && (
          <div className="bg-surface-container-lowest border border-primary-fixed rounded-xl p-4 space-y-1.5">
            <div className="flex items-center gap-1.5 text-primary font-body-sm font-semibold">
              <span className="material-symbols-outlined text-[16px]">location_on</span>
              <span>
                Điểm hẹn: {[data.pickup_pin_label, data.meeting_time_text].filter(Boolean).join(" • ")}
              </span>
            </div>
            {data.pickup_pin_lat != null && data.pickup_pin_lng != null && (
              <div className="pl-5">
                <p className="font-mono-md text-on-surface-variant">
                  {data.pickup_pin_lat.toFixed(4)}° N, {data.pickup_pin_lng.toFixed(4)}° E
                </p>
                <NavigationLinks
                  place={{
                    label: data.pickup_pin_label || "điểm hẹn",
                    latitude: data.pickup_pin_lat,
                    longitude: data.pickup_pin_lng,
                  }}
                />
              </div>
            )}
          </div>
        )}
        {(data.meeting_reminder_text || data.meeting_reminder_at || data.checklist_json?.length) ? (
          <section className="space-y-2 rounded-xl border border-outline-variant p-3 text-body-sm">
            <h2 className="font-semibold">Chuẩn bị điểm hẹn</h2>
            {data.meeting_reminder_text && <p>{data.meeting_reminder_text}</p>}
            {data.meeting_reminder_at && (
              <p>Nhắc lúc {new Date(data.meeting_reminder_at).toLocaleString("vi-VN")}</p>
            )}
            <ul className="space-y-1">
              {data.checklist_json?.map((item, index) => (
                <li key={index}><label className="flex items-center gap-2"><input type="checkbox" checked={item.done} disabled />{item.label}</label></li>
              ))}
            </ul>
          </section>
        ) : null}

        {mapPoints.length > 0 && (
          <PoiMap
            points={mapPoints}
            route={routeOnMap(stops.length > 0 ? stops : liveStops, data.itinerary?.route_segments)}
            heightClass="h-[300px]"
          />
        )}

        {/* Vertical Timeline */}
        <section className="pt-1">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-headline-sm text-headline-sm text-on-surface">Lịch trình chi tiết</h2>
            <span className="font-mono-sm text-on-surface-variant">
              {stops.length || liveStops.length} điểm dừng
            </span>
          </div>
          {Array.from(new Set(stops.map((s) => s.day_number || 1))).map((day, _, days) => (
            <div key={day}>
              {days.length > 1 && <p className="text-body-sm font-semibold text-on-surface">Ngày {day}</p>}
              <DayRouteLinks
                places={stops
                  .filter((s) => (s.day_number || 1) === day)
                  .map((s) => ({ ...s, label: s.canonical_name }))}
              />
            </div>
          ))}
          {stops.length === 0 && <DayRouteLinks places={mapPoints} />}

          <div className="relative pl-5 space-y-3">
            <div className="absolute left-[7px] top-3 bottom-3 w-px bg-outline-variant" />
            {stops.length > 0
              ? stops.map((s, idx) => (
                  <div key={`${s.destination_id}-${idx}`} className="relative">
                    <div className="absolute -left-5 top-4 w-3.5 h-3.5 rounded-full bg-primary-container border-2 border-surface-container-lowest" />
                    <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4 space-y-2">
                      <span className="font-mono-md text-primary font-semibold">
                        Ngày {s.day_number || 1} • {s.planned_time || "09:00"}
                      </span>
                      <h3 className="font-headline-sm text-headline-sm text-on-surface">{s.canonical_name}</h3>
                      <p className="font-mono-sm text-on-surface-variant">
                        {CATEGORY_LABELS[s.category] || "Địa điểm"}
                      </p>
                      <NavigationLinks place={{ ...s, label: s.canonical_name }} />
                    </div>
                  </div>
                ))
              : liveStops.map((s, idx) => (
                  <div key={`${s.destination_id}-${idx}`} className="relative">
                    <div className="absolute -left-5 top-4 w-3.5 h-3.5 rounded-full bg-primary-container border-2 border-surface-container-lowest" />
                    <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4 space-y-1.5">
                      <span className="font-mono-md text-primary font-semibold">
                        {[s.time_slot, `Điểm ${idx + 1}`].filter(Boolean).join(" • ")}
                      </span>
                      <h3 className="font-headline-sm text-headline-sm text-on-surface">{s.canonical_name}</h3>
                      {s.note && <p className="text-body-sm text-on-surface-variant">{s.note}</p>}
                      {s.latitude != null && s.longitude != null && (
                        <NavigationLinks
                          place={{ label: s.canonical_name, latitude: s.latitude, longitude: s.longitude }}
                        />
                      )}
                    </div>
                  </div>
                ))}
          </div>
        </section>
        {data.id && partnerStop && (
          <section className="space-y-2 text-body-sm">
            {liveStops.length > 1 && (
              <label className="grid gap-1">
                Điểm đến để xem đối tác
                <select value={partnerStop.destination_id} onChange={(event) => setPartnerStopId(event.target.value)}
                  className="rounded border border-outline-variant bg-white p-2">
                  {liveStops.map((stop, index) => <option key={index} value={stop.destination_id}>{stop.canonical_name}</option>)}
                </select>
              </label>
            )}
            <LivePartnerLinks key={partnerStop.destination_id} itineraryId={data.id} destinationId={partnerStop.destination_id} />
          </section>
        )}
      </div>

      {/* Sticky Bottom Utility Bar (64px) */}
      <footer className="sticky bottom-0 z-40 h-16 bg-surface-container-lowest border-t border-outline-variant px-4 flex items-center justify-between gap-3">
        <div className="space-y-1 text-body-sm">
          <button
            type="button"
            disabled={savingOffline}
            onClick={() => void saveSnapshot()}
            className="rounded-lg border border-outline-variant px-2 py-1 text-primary"
          >
            {savingOffline ? "Đang lưu…" : "Lưu để xem khi mất mạng"}
          </button>
          {snapshot && <p role="status">Đã lưu lịch trình để xem khi mất mạng lúc {new Date(snapshot.savedAt).toLocaleString("vi-VN")}.</p>}
          {offlineError && <p role="alert" className="text-error">{offlineError}</p>}
        </div>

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
