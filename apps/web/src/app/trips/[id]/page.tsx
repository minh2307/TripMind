"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Download,
  RefreshCw,
  Route as RouteIcon,
  Save,
  Share2,
  ShieldAlert,
  Trash2,
  Wallet,
} from "lucide-react";
import {
  ApiError,
  apiFetch,
  DestinationItem,
  loadOfflineTrip,
  saveOfflineTrip,
  TripDetail,
  TripStop,
} from "@/lib/api";
import { PoiMap } from "@/components/PoiMap";
import { TripFinancePanel } from "@/components/TripFinancePanel";

export default function TripDetailPage() {
  const params = useParams<{ id: string }>();
  const tripId = params.id;

  const [trip, setTrip] = useState<TripDetail | null>(null);
  const [stops, setStops] = useState<TripStop[]>([]);
  const [goldPool, setGoldPool] = useState<DestinationItem[]>([]);
  const [searchPoi, setSearchPoi] = useState("");
  const [activeTab, setActiveTab] = useState<"route" | "finance">("route");
  const [saving, setSaving] = useState(false);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [offlineMsg, setOfflineMsg] = useState<string | null>(null);
  const [planBInfo, setPlanBInfo] = useState<string | null>(null);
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
        setOfflineMsg(`Đang xem bản lưu offline (${offline.savedAt})`);
      } else {
        setError(err instanceof ApiError ? err.message : "Không thể tải chuyến đi.");
      }
    }
  }, [tripId]);

  const loadGoldPool = useCallback(async (queryText: string) => {
    try {
      const qs = queryText.trim()
        ? `?q=${encodeURIComponent(queryText.trim())}&page_size=12`
        : "?page_size=12";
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
        duration_minutes: 60,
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
  }

  async function saveStops() {
    setSaving(true);
    setError(null);
    try {
      const payload = {
        stops: stops.map((s, idx) => ({
          destination_id: s.destination_id,
          day_number: 1,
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
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể lưu điểm dừng.");
    } finally {
      setSaving(false);
    }
  }

  async function handlePlanBSwap(destinationId: string) {
    setPlanBInfo(null);
    setError(null);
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
        setPlanBInfo("Đã đổi sang điểm Plan B gần nhất từ Gold DB.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không tìm thấy điểm Plan B phù hợp.");
    }
  }

  async function handleGenerateShare() {
    setError(null);
    try {
      const res = await apiFetch<{ share_token: string; share_url: string }>(
        `/api/v1/trips/${tripId}/share`,
        { method: "POST", body: JSON.stringify({ expires_in_hours: 168 }) }
      );
      setShareUrl(res.share_url);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tạo ShareLink.");
    }
  }

  function handleSaveOffline() {
    if (!trip) return;
    saveOfflineTrip(tripId, { ...trip, stops });
    setOfflineMsg("Đã lưu snapshot lịch trình vào bộ nhớ offline trình duyệt.");
  }

  if (!trip && error) {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-700">
        {error}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link href="/trips" className="text-xs font-semibold text-brand-primary hover:underline">
            ← Quay lại danh sách chuyến đi
          </Link>
          <h1 className="mt-1 text-2xl font-bold text-brand-ink">
            {trip?.title || "Đang tải chuyến đi..."}
          </h1>
          {trip && (
            <p className="font-mono-code text-xs text-slate-500">
              {trip.start_date} → {trip.end_date} • {trip.transport_mode} •{" "}
              {trip.total_distance_km} km • {trip.total_duration_minutes} phút
            </p>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={handleSaveOffline}
            className="inline-flex items-center gap-1.5 rounded-lg border border-brand-border bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-4 w-4" />
            Lưu Offline
          </button>
          <button
            type="button"
            onClick={handleGenerateShare}
            className="inline-flex items-center gap-1.5 rounded-lg bg-brand-primary px-3.5 py-2 text-xs font-semibold text-white hover:bg-sky-600"
          >
            <Share2 className="h-4 w-4" />
            Tạo ShareLink
          </button>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          <ShieldAlert className="h-4 w-4" />
          {error}
        </div>
      )}
      {offlineMsg && (
        <div className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-xs font-medium text-brand-deep">
          {offlineMsg}
        </div>
      )}
      {planBInfo && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs font-medium text-emerald-800">
          {planBInfo}
        </div>
      )}
      {shareUrl && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
          Link chia sẻ read-only:{" "}
          <Link href={shareUrl} className="font-mono-code font-bold underline">
            {shareUrl}
          </Link>
        </div>
      )}

      {/* Workspace Tabs */}
      <div className="flex gap-2 border-b border-brand-border pb-2">
        <button
          type="button"
          onClick={() => setActiveTab("route")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold ${
            activeTab === "route"
              ? "bg-sky-50 text-brand-deep"
              : "text-slate-600 hover:bg-slate-100"
          }`}
        >
          <RouteIcon className="h-4 w-4" />
          Lộ trình Valhalla & Plan B
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("finance")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold ${
            activeTab === "finance"
              ? "bg-sky-50 text-brand-deep"
              : "text-slate-600 hover:bg-slate-100"
          }`}
        >
          <Wallet className="h-4 w-4" />
          Ngân sách M6 & Chia tiền M8
        </button>
      </div>

      {activeTab === "route" ? (
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Left: Ordered Stops */}
          <div className="space-y-4 lg:col-span-6">
            <div className="rounded-xl border border-brand-border bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-base font-bold text-brand-ink">
                  Điểm dừng ({stops.length})
                </h2>
                <button
                  type="button"
                  onClick={saveStops}
                  disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-brand-accent px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-orange-700 disabled:opacity-60"
                >
                  <Save className="h-3.5 w-3.5" />
                  {saving ? "Đang lưu..." : "Lưu & Tính tuyến"}
                </button>
              </div>

              {stops.length === 0 ? (
                <p className="py-6 text-center text-sm text-slate-500">
                  Chưa có điểm dừng. Chọn POI Gold từ bảng bên dưới để thêm vào lộ trình.
                </p>
              ) : (
                <div className="space-y-2">
                  {stops.map((stop, idx) => (
                    <div
                      key={`${stop.destination_id}-${idx}`}
                      className="flex items-center justify-between gap-2 rounded-xl border border-brand-border bg-brand-subtle p-3"
                    >
                      <div>
                        <div className="text-sm font-bold text-brand-ink">
                          <span className="font-mono-code mr-1.5 text-brand-primary">
                            #{idx + 1}
                          </span>
                          {stop.canonical_name}
                        </div>
                        <div className="font-mono-code text-[11px] text-slate-500">
                          {stop.category} • Tỉnh {stop.province_code}
                        </div>
                      </div>

                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => handlePlanBSwap(stop.destination_id)}
                          title="Chữa cháy Plan B"
                          className="inline-flex items-center gap-1 rounded border border-amber-300 bg-amber-50 px-2 py-1 text-[11px] font-semibold text-amber-800 hover:bg-amber-100"
                        >
                          <RefreshCw className="h-3 w-3" />
                          Plan B
                        </button>
                        <button
                          type="button"
                          onClick={() => moveStop(idx, -1)}
                          className="rounded border border-brand-border bg-white p-1 hover:bg-slate-100"
                        >
                          <ArrowUp className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => moveStop(idx, 1)}
                          className="rounded border border-brand-border bg-white p-1 hover:bg-slate-100"
                        >
                          <ArrowDown className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => removeStop(idx)}
                          className="rounded border border-brand-border bg-white p-1 text-red-600 hover:bg-red-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Pick from Gold DB */}
            <div className="rounded-xl border border-brand-border bg-white p-4 shadow-sm">
              <h3 className="text-sm font-bold text-brand-ink">Thêm POI từ Gold DB</h3>
              <div className="mt-2 flex gap-2">
                <input
                  type="text"
                  value={searchPoi}
                  onChange={(e) => setSearchPoi(e.target.value)}
                  placeholder="Tìm địa điểm Gold..."
                  className="flex-1 rounded-lg border border-brand-border px-3 py-1.5 text-sm"
                />
                <button
                  type="button"
                  onClick={() => void loadGoldPool(searchPoi)}
                  className="rounded-lg bg-brand-primary px-3 py-1.5 text-xs font-semibold text-white"
                >
                  Tìm
                </button>
              </div>
              <div className="mt-3 max-h-64 space-y-1.5 overflow-y-auto">
                {goldPool.map((poi) => (
                  <div
                    key={poi.destination_id}
                    className="flex items-center justify-between rounded-lg border border-brand-border bg-brand-subtle px-3 py-2 text-xs"
                  >
                    <div>
                      <span className="font-semibold text-brand-ink">{poi.canonical_name}</span>
                      <span className="ml-2 text-slate-500">({poi.category})</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => addGoldStop(poi)}
                      className="rounded bg-sky-100 px-2.5 py-1 font-semibold text-brand-deep hover:bg-sky-200"
                    >
                      + Thêm
                    </button>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Right: Map + Route Segments */}
          <div className="space-y-4 lg:col-span-6">
            <PoiMap
              points={stops.map((s, idx) => ({
                id: s.destination_id,
                label: s.canonical_name,
                latitude: s.latitude,
                longitude: s.longitude,
                order: idx + 1,
              }))}
              showRouteLine={stops.length >= 2}
              heightClass="h-[360px]"
            />

            <div className="rounded-xl border border-brand-border bg-white p-4 shadow-sm">
              <h3 className="text-sm font-bold text-brand-ink">
                Chặng di chuyển ({trip?.route_segments?.length || 0})
              </h3>
              <div className="mt-2 space-y-2">
                {(trip?.route_segments || []).map((seg, idx) => (
                  <div
                    key={`${seg.from_destination_id}-${seg.to_destination_id}-${idx}`}
                    className="flex items-center justify-between rounded-lg border border-brand-border bg-brand-subtle px-3 py-2 text-xs"
                  >
                    <span>
                      <b>{seg.from_name || "Điểm A"}</b> → <b>{seg.to_name || "Điểm B"}</b>
                    </span>
                    <span className="font-mono-code text-brand-deep">
                      {seg.distance_km} km • {seg.duration_minutes} phút ({seg.routing_engine}
                      {seg.cache_hit ? " • CACHE" : ""})
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      ) : (
        <TripFinancePanel tripId={tripId} />
      )}
    </div>
  );
}
