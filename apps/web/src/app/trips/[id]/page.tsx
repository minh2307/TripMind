"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  apiFetch,
  DestinationItem,
  formatVnd,
  loadOfflineTrip,
  saveOfflineTrip,
  TripDetail,
  TripStop,
} from "@/lib/api";
import { PoiMap } from "@/components/PoiMap";
import { TripFinancePanel } from "@/components/TripFinancePanel";

export default function TripDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const tripId = params.id;

  const [trip, setTrip] = useState<TripDetail | null>(null);
  const [stops, setStops] = useState<TripStop[]>([]);
  const [goldPool, setGoldPool] = useState<DestinationItem[]>([]);
  const [searchPoi, setSearchPoi] = useState("");
  const [editingIdx, setEditingIdx] = useState<number | null>(null);
  const [activeWorkspace, setActiveWorkspace] = useState<"builder" | "finance">("builder");
  const [saving, setSaving] = useState(false);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [offlineSaved, setOfflineSaved] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadTrip = useCallback(async () => {
    try {
      const data = await apiFetch<TripDetail>(`/api/v1/trips/${tripId}`);
      setTrip(data);
      setStops(data.stops || []);
    } catch (err) {
      const offline = loadOfflineTrip<TripDetail>(tripId);
      if (offline) {
        setTrip(offline.data);
        setStops(offline.data.stops || []);
        setNotice(`Đang mở bản lưu Offline (${offline.savedAt})`);
      } else {
        setError(err instanceof ApiError ? err.message : "Không thể tải tuyến đi.");
      }
    }
  }, [tripId]);

  const loadGoldPool = useCallback(async (queryText: string) => {
    try {
      const qs = queryText.trim()
        ? `?q=${encodeURIComponent(queryText.trim())}&page_size=15`
        : "?page_size=15";
      const res = await apiFetch<{ items: DestinationItem[] }>(`/api/v1/destinations${qs}`);
      setGoldPool(res.items || []);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    void loadTrip();
    void loadGoldPool("");
  }, [loadTrip, loadGoldPool]);

  function addGoldStop(poi: DestinationItem) {
    setStops((prev) => [
      ...prev,
      {
        destination_id: poi.destination_id,
        canonical_name: poi.canonical_name,
        category: poi.category,
        latitude: poi.latitude,
        longitude: poi.longitude,
        province_code: poi.province_code,
        estimated_ticket_price_vnd: poi.estimated_ticket_price_vnd,
        verification_status: poi.verification_status,
        data_quality_score: poi.data_quality_score,
        day_number: 1,
        stop_order: prev.length + 1,
        planned_time: "09:00",
        duration_minutes: 60,
        note: "",
      },
    ]);
  }

  function moveStop(index: number, delta: -1 | 1) {
    setStops((prev) => {
      const target = index + delta;
      if (target < 0 || target >= prev.length) return prev;
      const copy = [...prev];
      const [item] = copy.splice(index, 1);
      copy.splice(target, 0, item);
      return copy.map((s, idx) => ({ ...s, stop_order: idx + 1 }));
    });
  }

  function removeStop(index: number) {
    setStops((prev) =>
      prev.filter((_, i) => i !== index).map((s, idx) => ({ ...s, stop_order: idx + 1 }))
    );
    if (editingIdx === index) setEditingIdx(null);
  }

  function updateStopField(index: number, patch: Partial<TripStop>) {
    setStops((prev) => prev.map((s, idx) => (idx === index ? { ...s, ...patch } : s)));
  }

  async function saveStops() {
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const payload = {
        stops: stops.map((s, idx) => ({
          destination_id: s.destination_id,
          day_number: s.day_number || 1,
          stop_order: idx + 1,
          planned_time: s.planned_time || null,
          duration_minutes: s.duration_minutes || 60,
          note: s.note || null,
        })),
      };
      const res = await apiFetch<{
        stops: TripStop[];
        route_segments: TripDetail["route_segments"];
        total_distance_km: number;
        total_duration_minutes: number;
      }>(`/api/v1/trips/${tripId}/stops`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      setStops(res.stops);
      setTrip((prev) =>
        prev
          ? {
              ...prev,
              stops: res.stops,
              route_segments: res.route_segments,
              total_distance_km: res.total_distance_km,
              total_duration_minutes: res.total_duration_minutes,
            }
          : prev
      );
      setEditingIdx(null);
      setNotice("Đã lưu thứ tự điểm dừng & tính lại tuyến đường Valhalla.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể lưu điểm dừng.");
    } finally {
      setSaving(false);
    }
  }

  async function handlePlanBSwap(destinationId: string) {
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch<{
        swapped: boolean;
        stops?: TripStop[];
        route_segments?: TripDetail["route_segments"];
        total_distance_km?: number;
        total_duration_minutes?: number;
      }>(`/api/v1/trips/${tripId}/plan-b`, {
        method: "POST",
        body: JSON.stringify({
          destination_id: destinationId,
          radius_km: 50,
          apply_swap: true,
        }),
      });
      if (res.swapped && res.stops) {
        setStops(res.stops);
        setTrip((prev) =>
          prev
            ? {
                ...prev,
                stops: res.stops || prev.stops,
                route_segments: res.route_segments || prev.route_segments,
                total_distance_km: res.total_distance_km ?? prev.total_distance_km,
                total_duration_minutes:
                  res.total_duration_minutes ?? prev.total_duration_minutes,
              }
            : prev
        );
        setNotice("Đã hoán đổi sang điểm Plan B gần nhất từ Gold DB.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không tìm thấy điểm Plan B trong bán kính.");
    }
  }

  async function handleGenerateShare() {
    setError(null);
    try {
      const res = await apiFetch<{ share_url: string }>(`/api/v1/trips/${tripId}/share`, {
        method: "POST",
        body: JSON.stringify({ expires_in_hours: 168 }),
      });
      setShareUrl(res.share_url);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tạo ShareLink.");
    }
  }

  async function handleDeleteTrip() {
    try {
      await apiFetch(`/api/v1/trips/${tripId}`, { method: "DELETE" });
      router.push("/trips");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể xóa tuyến đi.");
    }
  }

  return (
    <div className="flex flex-col min-h-[calc(100vh-4rem)] bg-surface">
      {/* SUB-HEADER (Stitch Trip Editor Header) */}
      <div className="bg-surface-container-lowest border-b border-outline-variant sticky top-16 z-30">
        <div className="max-w-[1600px] mx-auto px-4 lg:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <Link
              href="/trips"
              className="w-8 h-8 rounded-lg border border-outline-variant bg-surface-container-lowest hover:bg-surface-container-low flex items-center justify-center text-on-surface-variant"
            >
              <span className="material-symbols-outlined text-[18px]">arrow_back</span>
            </Link>
            <div className="min-w-0">
              <h1 className="text-headline-sm font-headline-sm text-on-surface truncate">
                {trip?.title || "Đang tải tuyến đi..."}
              </h1>
              {trip && (
                <p className="font-mono-sm text-mono-sm text-on-surface-variant">
                  {trip.start_date} → {trip.end_date} • {trip.transport_mode} •{" "}
                  {trip.total_distance_km} km • {trip.total_duration_minutes} phút
                </p>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="inline-flex rounded-lg border border-outline-variant bg-surface p-0.5">
              <button
                type="button"
                onClick={() => setActiveWorkspace("builder")}
                className={`px-3 py-1 rounded-md text-body-sm font-semibold ${
                  activeWorkspace === "builder"
                    ? "bg-primary text-on-primary"
                    : "text-on-surface-variant"
                }`}
              >
                Lộ trình Valhalla
              </button>
              <button
                type="button"
                onClick={() => setActiveWorkspace("finance")}
                className={`px-3 py-1 rounded-md text-body-sm font-semibold ${
                  activeWorkspace === "finance"
                    ? "bg-primary text-on-primary"
                    : "text-on-surface-variant"
                }`}
              >
                Ngân sách M6 &amp; Chia tiền M8
              </button>
            </div>

            <label className="inline-flex items-center gap-2 cursor-pointer select-none px-2">
              <span className="text-body-sm text-on-surface-variant">Lưu Offline</span>
              <input
                type="checkbox"
                checked={offlineSaved}
                onChange={(e) => {
                  setOfflineSaved(e.target.checked);
                  if (e.target.checked && trip) {
                    saveOfflineTrip(tripId, { ...trip, stops });
                    setNotice("Đã lưu bản Offline vào trình duyệt.");
                  }
                }}
                className="sr-only peer"
              />
              <span className="w-9 h-5 bg-surface-container-highest border border-outline-variant rounded-full relative peer-checked:bg-primary-container after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:w-3.5 after:h-3.5 after:rounded-full after:bg-white after:transition-transform peer-checked:after:translate-x-4" />
            </label>

            <button
              type="button"
              onClick={saveStops}
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-primary hover:bg-on-primary-fixed-variant text-on-primary text-body-sm font-semibold disabled:opacity-60"
            >
              <span className="material-symbols-outlined text-[16px]">save</span>
              <span>{saving ? "Đang lưu..." : "Lưu lộ trình"}</span>
            </button>

            <button
              type="button"
              onClick={handleGenerateShare}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-tertiary-container hover:bg-tertiary text-on-tertiary text-body-sm font-semibold"
            >
              <span className="material-symbols-outlined text-[16px]">share</span>
              <span>Chia sẻ tuyến đi</span>
            </button>

            <button
              type="button"
              onClick={handleDeleteTrip}
              title="Xóa tuyến đi"
              className="w-8 h-8 rounded-lg border border-outline-variant bg-surface-container-lowest hover:bg-error-container hover:text-error flex items-center justify-center text-on-surface-variant"
            >
              <span className="material-symbols-outlined text-[18px]">delete</span>
            </button>
          </div>
        </div>
      </div>

      {/* Notices */}
      <div className="max-w-[1600px] w-full mx-auto px-4 lg:px-6 pt-3 space-y-2">
        {error && (
          <div className="rounded-xl border border-error bg-error-container p-3 text-body-sm text-on-error-container">
            {error}
          </div>
        )}
        {notice && (
          <div className="rounded-xl border border-primary-fixed-dim bg-primary-fixed p-3 text-body-sm font-medium text-on-primary-fixed-variant">
            {notice}
          </div>
        )}
        {shareUrl && (
          <div className="rounded-xl border border-primary-fixed-dim bg-surface-container-lowest p-3 text-body-sm">
            Liên kết chia sẻ read-only:{" "}
            <Link href={shareUrl} className="font-mono-md font-bold text-primary underline">
              {shareUrl}
            </Link>
          </div>
        )}
      </div>

      {activeWorkspace === "finance" ? (
        <div className="max-w-7xl w-full mx-auto px-4 lg:px-6 py-5">
          <TripFinancePanel tripId={tripId} />
        </div>
      ) : (
        /* 3-COLUMN WORKSPACE (26% - 44% - 30%) */
        <div className="flex-1 w-full max-w-[1600px] mx-auto px-4 lg:px-6 py-4 grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* CỘT TRÁI (3 cols ~ 25%): GỢI Ý ĐIỂM ĐẾN GOLD DB */}
          <section className="lg:col-span-3 bg-surface-container-lowest border border-outline-variant rounded-2xl shadow-sm flex flex-col lg:h-[calc(100vh-180px)] lg:sticky lg:top-[140px] overflow-hidden">
            <div className="p-4 border-b border-outline-variant space-y-3 shrink-0">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-body-md font-bold text-on-surface">Gợi ý điểm đến Gold</h2>
                <span className="font-mono-sm text-primary bg-primary-fixed px-2 py-0.5 rounded">
                  {goldPool.length} POI
                </span>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void loadGoldPool(searchPoi);
                }}
                className="flex gap-1.5"
              >
                <input
                  type="text"
                  value={searchPoi}
                  onChange={(e) => setSearchPoi(e.target.value)}
                  placeholder="Tìm địa điểm Gold..."
                  className="flex-1 h-9 px-3 rounded-lg bg-white border border-outline-variant text-body-sm"
                />
                <button
                  type="submit"
                  className="h-9 px-3 rounded-lg bg-primary text-on-primary text-body-sm font-semibold"
                >
                  Tìm
                </button>
              </form>
            </div>

            <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
              {goldPool.map((poi) => (
                <div
                  key={poi.destination_id}
                  className="p-3 rounded-xl border border-outline-variant bg-surface-container-lowest hover:border-primary-container transition-all flex items-start gap-2.5"
                >
                  <div className="w-10 h-10 rounded-lg bg-primary-fixed flex items-center justify-center text-primary shrink-0">
                    <span className="material-symbols-outlined text-[20px]">location_on</span>
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-body-sm font-bold text-on-surface truncate">
                        {poi.canonical_name}
                      </h3>
                      <button
                        type="button"
                        onClick={() => addGoldStop(poi)}
                        className="px-2 py-1 rounded-lg bg-primary-fixed hover:bg-primary text-on-primary-fixed-variant hover:text-on-primary text-[11px] font-semibold shrink-0 transition-colors"
                      >
                        + Thêm
                      </button>
                    </div>
                    <p className="text-[11px] text-on-surface-variant mt-0.5">
                      Tỉnh {poi.province_code} • {poi.category} •{" "}
                      {formatVnd(poi.estimated_ticket_price_vnd)}
                    </p>
                    <div className="mt-1 inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-secondary-fixed text-on-secondary-fixed-variant text-[10px] font-mono-sm">
                      DQ {poi.data_quality_score}/100
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* CỘT GIỮA (5 cols ~ 42%): LỊCH TRÌNH THEO ĐIỂM DỪNG */}
          <section className="lg:col-span-5 flex flex-col space-y-3">
            {/* Quick Summary Bar */}
            <div className="px-4 py-2.5 rounded-xl bg-primary-fixed/70 border border-primary-fixed-dim text-body-sm text-on-primary-fixed-variant flex flex-wrap items-center gap-x-2.5 gap-y-1">
              <span className="font-semibold text-on-surface">{stops.length} điểm dừng</span>
              <span>•</span>
              <span className="font-mono-md">{trip?.total_distance_km || 0} km</span>
              <span>•</span>
              <span>
                {trip?.total_duration_minutes || 0} phút ({trip?.transport_mode || "CAR"})
              </span>
            </div>

            {stops.length === 0 ? (
              <div className="bg-surface-container-lowest border border-outline-variant rounded-2xl p-8 text-center text-on-surface-variant">
                Chưa có điểm dừng. Nhấn <b>+ Thêm</b> ở cột gợi ý bên trái để dựng lộ trình.
              </div>
            ) : (
              <div className="space-y-0">
                {stops.map((stop, idx) => {
                  const isEditing = editingIdx === idx;
                  const seg = trip?.route_segments?.[idx];
                  return (
                    <div key={`${stop.destination_id}-${idx}`}>
                      <div
                        className={`bg-surface-container-lowest rounded-2xl p-4 shadow-sm transition-all ${
                          isEditing
                            ? "border-2 border-primary-container"
                            : "border border-outline-variant"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-start gap-2.5 min-w-0">
                            <span className="w-7 h-7 rounded-full bg-primary-container text-white font-mono-sm font-bold flex items-center justify-center shrink-0 mt-0.5">
                              {String(idx + 1).padStart(2, "0")}
                            </span>
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono-sm font-semibold text-on-primary-fixed-variant bg-primary-fixed px-2 py-0.5 rounded-md">
                                  {stop.planned_time || "09:00"} ({stop.duration_minutes}p)
                                </span>
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-secondary-fixed text-on-secondary-fixed-variant text-[11px] font-medium">
                                  DQ {stop.data_quality_score}/100
                                </span>
                              </div>
                              <h3 className="text-body-md font-bold text-on-surface mt-1">
                                {stop.canonical_name}
                              </h3>
                              {stop.note && !isEditing && (
                                <p className="text-body-sm text-on-surface-variant mt-1 bg-surface px-2.5 py-1 rounded-lg border border-outline-variant/60">
                                  {stop.note}
                                </p>
                              )}
                            </div>
                          </div>

                          <div className="flex items-center gap-1 shrink-0">
                            <button
                              type="button"
                              onClick={() => handlePlanBSwap(stop.destination_id)}
                              className="px-2.5 py-1 rounded-lg bg-tertiary-fixed border border-tertiary-fixed-dim text-on-tertiary-fixed-variant text-[11px] font-semibold"
                            >
                              Đổi Plan B
                            </button>
                            <button
                              type="button"
                              onClick={() => moveStop(idx, -1)}
                              className="w-7 h-7 rounded-lg text-on-surface-variant hover:bg-surface-container-low flex items-center justify-center"
                            >
                              <span className="material-symbols-outlined text-[16px]">
                                arrow_upward
                              </span>
                            </button>
                            <button
                              type="button"
                              onClick={() => moveStop(idx, 1)}
                              className="w-7 h-7 rounded-lg text-on-surface-variant hover:bg-surface-container-low flex items-center justify-center"
                            >
                              <span className="material-symbols-outlined text-[16px]">
                                arrow_downward
                              </span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingIdx(isEditing ? null : idx)}
                              className="w-7 h-7 rounded-lg text-primary hover:bg-primary-fixed flex items-center justify-center"
                            >
                              <span className="material-symbols-outlined text-[16px]">edit</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => removeStop(idx)}
                              className="w-7 h-7 rounded-lg text-on-surface-variant hover:text-error hover:bg-error-container flex items-center justify-center"
                            >
                              <span className="material-symbols-outlined text-[16px]">delete</span>
                            </button>
                          </div>
                        </div>

                        {isEditing && (
                          <div className="mt-3.5 pt-3.5 border-t border-primary-fixed bg-primary-fixed/30 -mx-4 -mb-4 px-4 pb-4 rounded-b-2xl space-y-3">
                            <div className="grid grid-cols-2 gap-3">
                              <div>
                                <label className="block text-[11px] font-semibold text-on-surface-variant uppercase mb-1">
                                  Giờ dự kiến
                                </label>
                                <input
                                  type="text"
                                  value={stop.planned_time || ""}
                                  onChange={(e) =>
                                    updateStopField(idx, { planned_time: e.target.value })
                                  }
                                  placeholder="09:00"
                                  className="w-full h-9 px-2.5 rounded-lg border border-outline-variant bg-white font-mono-sm"
                                />
                              </div>
                              <div>
                                <label className="block text-[11px] font-semibold text-on-surface-variant uppercase mb-1">
                                  Thời lượng (phút)
                                </label>
                                <input
                                  type="number"
                                  min={10}
                                  value={stop.duration_minutes}
                                  onChange={(e) =>
                                    updateStopField(idx, {
                                      duration_minutes: parseInt(e.target.value, 10) || 60,
                                    })
                                  }
                                  className="w-full h-9 px-2.5 rounded-lg border border-outline-variant bg-white font-mono-sm"
                                />
                              </div>
                            </div>
                            <div>
                              <label className="block text-[11px] font-semibold text-on-surface-variant uppercase mb-1">
                                Ghi chú cá nhân
                              </label>
                              <input
                                type="text"
                                value={stop.note || ""}
                                onChange={(e) => updateStopField(idx, { note: e.target.value })}
                                placeholder="Gửi xe, vé cổng sau..."
                                className="w-full h-9 px-3 rounded-lg border border-outline-variant bg-white text-body-sm"
                              />
                            </div>
                          </div>
                        )}
                      </div>

                      {seg && (
                        <div className="flex items-center gap-2 px-6 py-2 text-[11px] text-on-surface-variant">
                          <span className="w-0.5 h-5 bg-outline-variant block ml-3" />
                          <span className="material-symbols-outlined text-[14px] text-primary-container">
                            route
                          </span>
                          <span className="font-mono-sm">
                            {seg.distance_km} km • {seg.duration_minutes} phút ({seg.routing_engine}
                            {seg.cache_hit ? " • CACHE" : ""})
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* CỘT PHẢI (4 cols ~ 33%): BẢN ĐỒ TƯƠNG TÁC */}
          <section className="lg:col-span-4 bg-surface-container-lowest border border-outline-variant rounded-2xl shadow-sm overflow-hidden lg:h-[calc(100vh-180px)] lg:sticky lg:top-[140px] min-h-[420px]">
            <PoiMap
              points={stops.map((s, idx) => ({
                id: s.destination_id,
                label: s.canonical_name,
                latitude: s.latitude,
                longitude: s.longitude,
                order: idx + 1,
              }))}
              showRouteLine={stops.length >= 2}
              className="w-full h-full"
            />
          </section>
        </div>
      )}
    </div>
  );
}
