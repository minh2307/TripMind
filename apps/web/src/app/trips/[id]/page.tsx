"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  apiFetch,
  DailyWeatherResponse,
  DestinationItem,
  formatDate,
  formatTicketPrice,
  formatTransportMode,
  getDateForDayNumber,
  getStoredToken,
  installOfflineViewer,
  isOutdoorCategory,
  loadOfflineTrip,
  removeOfflineTrip,
  saveOfflineTrip,
  TripDetail,
  TripStop,
} from "@/lib/api";
import { PoiMap } from "@/components/PoiMap";
import { DayRouteLinks, NavigationLinks } from "@/components/NavigationLinks";
import { routeOnMap } from "@/lib/navigation";
import { DestinationKnowledge } from "@/components/DestinationKnowledge";
import { TripFinancePanel } from "@/components/TripFinancePanel";
import { DailyWeatherStrip } from "@/components/WeatherStrip";
import { FieldError } from "@/components/FieldError";
import {
  FieldErrors,
  hasValidationErrors,
  validateDateRange,
  validateInt,
  validateOptionalText,
  validateRequiredText,
  validateTimeHHMM,
} from "@/lib/validation";

type StopField = "planned_time" | "duration_minutes" | "note";
type EditableTripStop = TripStop & { durationDraft?: string };
type TripMetadata = Pick<TripDetail, "title" | "start_date" | "end_date" | "transport_mode">;
type TripRoute = Pick<TripDetail, "stops" | "route_segments" | "total_distance_km" | "total_duration_minutes" | "routing_status" | "grounded_100_pct">;

/** Start a new stop when the previous one ends, leaving late evenings for the traveler to plan. */
function nextStartTime(previous?: EditableTripStop) {
  const [hour, minute] = (previous?.planned_time || "").split(":").map(Number);
  const end = hour * 60 + minute + (previous?.duration_minutes || 0);
  return end < 22 * 60 ? `${String(Math.floor(end / 60)).padStart(2, "0")}:${String(end % 60).padStart(2, "0")}` : "09:00";
}

export default function TripDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const tripId = params.id;

  const [trip, setTrip] = useState<TripDetail | null>(null);
  const [stops, setStops] = useState<EditableTripStop[]>([]);
  const [goldPool, setGoldPool] = useState<DestinationItem[]>([]);
  const [searchPoi, setSearchPoi] = useState("");
  const [searchPoiError, setSearchPoiError] = useState<string | undefined>(undefined);
  const [editingIdx, setEditingIdx] = useState<number | null>(null);
  const [stopErrors, setStopErrors] = useState<Record<number, FieldErrors<StopField>>>({});
  const [activeWorkspace, setActiveWorkspace] = useState<"builder" | "finance" | "knowledge">("builder");
  const [saving, setSaving] = useState(false);
  const [metadata, setMetadata] = useState<TripMetadata | null>(null);
  const [metadataError, setMetadataError] = useState<string | null>(null);
  const draggingIdx = useRef<number | null>(null);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [offlineSaved, setOfflineSaved] = useState(false);
  const [offlineBusy, setOfflineBusy] = useState(false);
  const [openedOffline, setOpenedOffline] = useState(false);
  const [weather, setWeather] = useState<DailyWeatherResponse | null>(null);
  const [weatherLoading, setWeatherLoading] = useState(false);
  const [selectedWeatherDate, setSelectedWeatherDate] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const dirty = Boolean(trip && stops !== trip.stops);
  const tripDays = trip
    ? Math.round((Date.parse(trip.end_date) - Date.parse(trip.start_date)) / 86_400_000) + 1
    : 1;
  const dayCount = Math.min(30, Math.max(1, tripDays || 1, ...stops.map((stop) => stop.day_number || 1)));
  const route = !dirty && !saving && trip?.routing_status !== "ROUTING_UNAVAILABLE" ? trip : null;

  const loadWeather = useCallback(async () => {
    setWeatherLoading(true);
    try {
      const w = await apiFetch<DailyWeatherResponse>(`/api/v1/trips/${tripId}/weather`);
      setWeather(w);
    } catch {
      // Weather is non-blocking; keep existing or offline snapshot
    } finally {
      setWeatherLoading(false);
    }
  }, [tripId]);

  const loadTrip = useCallback(async () => {
    try {
      const data = await apiFetch<TripDetail>(`/api/v1/trips/${tripId}`);
      setTrip(data);
      setStops(data.stops || []);
      setOpenedOffline(false);
      void loadWeather();
    } catch (err) {
      const offline = err instanceof TypeError && getStoredToken()
        ? loadOfflineTrip<TripDetail & { weather?: DailyWeatherResponse | null }>(tripId) : null;
      if (offline) {
        setTrip(offline.data);
        setStops(offline.data.stops || []);
        if (offline.data.weather) setWeather(offline.data.weather);
        setOpenedOffline(true);
        setNotice(`Đang mở bản đã lưu lúc ${new Date(offline.savedAt).toLocaleString("vi-VN")}. Kết nối lại để xem bản mới nhất.`);
      } else {
        if (err instanceof ApiError && err.status === 404) {
          removeOfflineTrip(tripId);
          setOfflineSaved(false);
        }
        setError(err instanceof ApiError ? err.message : "Không thể tải tuyến đi.");
      }
    }
  }, [tripId, loadWeather]);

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

  useEffect(() => {
    setOfflineSaved(Boolean(loadOfflineTrip(tripId)));
  }, [tripId]);

  // Keep the saved copy equal to what the server last confirmed, never to unsaved edits.
  useEffect(() => {
    if (!offlineSaved || !trip || dirty || openedOffline) return;
    try {
      saveOfflineTrip(tripId, { ...trip, weather });
    } catch {
      removeOfflineTrip(tripId);
      setOfflineSaved(false);
      setError("Không cập nhật được bản lưu ngoại tuyến vì trình duyệt hết chỗ lưu.");
    }
  }, [offlineSaved, trip, dirty, openedOffline, tripId, weather]);

  async function toggleOffline(keep: boolean) {
    if (!trip || offlineBusy) return;
    setError(null);
    setNotice(null);
    if (!keep) {
      removeOfflineTrip(tripId);
      setOfflineSaved(false);
      setNotice("Đã xóa bản lưu ngoại tuyến khỏi thiết bị này.");
      return;
    }
    setOfflineBusy(true);
    try {
      await installOfflineViewer("/trips/");
      saveOfflineTrip(tripId, { ...trip, weather });
      setOfflineSaved(true);
      setNotice("Đã lưu lịch trình. Khi mất mạng, hãy mở lại đúng địa chỉ trang này để xem.");
    } catch {
      removeOfflineTrip(tripId);
      setError("Trình duyệt này không lưu được lịch trình để xem khi mất mạng.");
    } finally {
      setOfflineBusy(false);
    }
  }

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
        day_number: prev.at(-1)?.day_number ?? 1,
        stop_order: prev.length + 1,
        planned_time: nextStartTime(prev.at(-1)),
        duration_minutes: 60,
        durationDraft: "60",
        note: "",
      },
    ]);
  }

  function moveStop(from: number, to: number) {
    if (saving || from === to || to < 0 || to >= stops.length) return;
    const ordered = [...stops];
    const [moved] = ordered.splice(from, 1);
    ordered.splice(to, 0, moved);
    const next = ordered.map((stop, index) => ({
      ...stop,
      day_number: stops[index].day_number,
      stop_order: index + 1,
    }));
    setStops(next);
    setEditingIdx(null);
    void saveStops(next);
  }

  function removeStop(index: number) {
    setStops((prev) =>
      prev.filter((_, i) => i !== index).map((s, idx) => ({ ...s, stop_order: idx + 1 }))
    );
    setStopErrors({});
    setEditingIdx(null);
  }

  function updateStopField(index: number, patch: Partial<EditableTripStop>) {
    setStops((prev) => prev.map((s, idx) => (idx === index ? { ...s, ...patch } : s)));
  }

  function changeStopDay(index: number, day: number) {
    const rest = stops.filter((_, i) => i !== index);
    const to = rest.filter((stop) => (stop.day_number || 1) <= day).length;
    rest.splice(to, 0, { ...stops[index], day_number: day });
    setStops(rest.map((stop, i) => ({ ...stop, stop_order: i + 1 })));
    setStopErrors({});
    setEditingIdx(to);
  }

  function validateSingleStop(stop: EditableTripStop): FieldErrors<StopField> {
    const durationRaw = stop.durationDraft ?? String(stop.duration_minutes ?? "");
    return {
      planned_time: validateTimeHHMM(stop.planned_time || "", "giờ dự kiến", false),
      duration_minutes: validateInt(durationRaw, "thời lượng", { min: 5, max: 1440 }),
      note: validateOptionalText(stop.note || "", "ghi chú cá nhân", 500),
    };
  }

  function handleApplyStopEdit(index: number) {
    const targetStop = stops[index];
    if (!targetStop) return;
    const errs = validateSingleStop(targetStop);
    if (hasValidationErrors(errs)) {
      setStopErrors((prev) => ({ ...prev, [index]: errs }));
      return;
    }
    setStopErrors((prev) => {
      const next = { ...prev };
      delete next[index];
      return next;
    });
    const parsedDuration = Number((targetStop.durationDraft ?? String(targetStop.duration_minutes)).trim());
    updateStopField(index, {
      planned_time: (targetStop.planned_time || "").trim() || null,
      duration_minutes: parsedDuration,
      durationDraft: String(parsedDuration),
      note: (targetStop.note || "").trim() || "",
    });
    setEditingIdx(null);
  }

  function applyRoute(result: TripRoute) {
    setOpenedOffline(false);
    setStops(result.stops);
    setTrip((prev) => prev && { ...prev, ...result });
  }

  async function saveMetadata() {
    if (!metadata || saving) return;
    const { startDate, endDate } = validateDateRange(metadata.start_date, metadata.end_date);
    const validation = validateRequiredText(metadata.title, "tên chuyến đi", { min: 2, max: 200 })
      || startDate || endDate;
    setMetadataError(validation ?? null);
    if (validation) return;
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const result = await apiFetch<TripDetail>(`/api/v1/trips/${tripId}`, {
        method: "PATCH",
        body: JSON.stringify({ ...metadata, title: metadata.title.trim() }),
      });
      setTrip((prev) => prev && { ...prev, ...result });
      if (!dirty) setStops(result.stops);
      setOpenedOffline(false);
      setMetadata(null);
      setSelectedWeatherDate(null);
      setWeather(null);
      void loadWeather();
    } catch (err) {
      setMetadataError(err instanceof ApiError ? err.message : "Không thể lưu thông tin chuyến đi.");
    } finally {
      setSaving(false);
    }
  }

  async function saveStops(nextStops = stops) {
    if (!trip || saving) return;
    setError(null);
    setNotice(null);
    const allErrors: Record<number, FieldErrors<StopField>> = {};
    let firstInvalidIdx: number | null = null;
    nextStops.forEach((s, idx) => {
      const errs = validateSingleStop(s);
      if (hasValidationErrors(errs)) {
        allErrors[idx] = errs;
        if (firstInvalidIdx === null) firstInvalidIdx = idx;
      }
    });
    if (firstInvalidIdx !== null) {
      setStopErrors(allErrors);
      setEditingIdx(firstInvalidIdx);
      setError("Vui lòng kiểm tra lại thông tin điểm dừng chưa hợp lệ.");
      return;
    }
    setStopErrors({});
    setSaving(true);
    try {
      const payload = {
        stops: nextStops.map((s, idx) => ({
          destination_id: s.destination_id,
          day_number: s.day_number || 1,
          stop_order: idx + 1,
          planned_time: (s.planned_time || "").trim() || null,
          duration_minutes: Number((s.durationDraft ?? String(s.duration_minutes)).trim()),
          note: (s.note || "").trim() || null,
        })),
      };
      const res = await apiFetch<TripRoute>(`/api/v1/trips/${tripId}/stops`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      applyRoute(res);
      setEditingIdx(null);
      setNotice("Đã lưu thứ tự điểm dừng.");
      void loadWeather();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể lưu điểm dừng.");
    } finally {
      setSaving(false);
    }
  }

  async function handlePlanBSwap(destinationId: string) {
    if (saving || dirty) return;
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const res = await apiFetch<TripRoute & { swapped: boolean }>(`/api/v1/trips/${tripId}/plan-b`, {
        method: "POST",
        body: JSON.stringify({
          destination_id: destinationId,
          radius_km: 50,
          apply_swap: true,
        }),
      });
      if (res.swapped && res.stops) {
        applyRoute(res);
        setNotice("Đã đổi sang điểm đến thay thế gần nhất.");
        void loadWeather();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không tìm thấy điểm Plan B trong bán kính.");
    } finally {
      setSaving(false);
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
    if (!window.confirm(`Xóa tuyến đi "${trip?.title ?? ""}"? Bạn không thể hoàn tác.`)) return;
    try {
      await apiFetch(`/api/v1/trips/${tripId}`, { method: "DELETE" });
      removeOfflineTrip(tripId);
      router.push("/trips");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể xóa tuyến đi.");
    }
  }

  return (
    <div className="flex flex-col min-h-[calc(100vh-4rem)] bg-surface">
      {/* SUB-HEADER (Stitch Trip Editor Header) */}
      <div className="bg-surface-container-lowest border-b border-outline-variant lg:sticky lg:top-16 z-30">
        <div className="w-full px-4 md:px-8 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <Link
              href="/trips"
              aria-label="Quay lại danh sách tuyến đi"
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
                  {formatDate(trip.start_date)} → {formatDate(trip.end_date)} • {formatTransportMode(trip.transport_mode)}
                  {route && ` • ${route.total_distance_km} km • ${route.total_duration_minutes} phút`}
                </p>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {trip && (
              <button
                type="button"
                disabled={saving || Boolean(metadata)}
                className="rounded-lg border border-outline-variant px-3 py-1 text-body-sm"
                onClick={() => {
                  const { title, start_date, end_date, transport_mode } = trip;
                  setMetadata({ title, start_date, end_date, transport_mode });
                  setMetadataError(null);
                }}
              >
                Sửa thông tin chuyến đi
              </button>
            )}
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
                Lộ trình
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
                Ngân sách và chia tiền
              </button>
              <button
                type="button"
                disabled={!trip}
                aria-pressed={activeWorkspace === "knowledge"}
                onClick={() => setActiveWorkspace("knowledge")}
                className={`rounded-md px-3 py-1 text-body-sm font-semibold ${activeWorkspace === "knowledge" ? "bg-primary text-on-primary" : "text-on-surface-variant"}`}
              >
                Hỏi đáp về điểm đến
              </button>
            </div>

            <label className="inline-flex items-center gap-2 cursor-pointer select-none px-2">
              <span className="text-body-sm text-on-surface-variant">Lưu để xem khi mất mạng</span>
              <input
                type="checkbox"
                checked={offlineSaved}
                disabled={!trip || saving || dirty || offlineBusy}
                onChange={(e) => void toggleOffline(e.target.checked)}
                className="sr-only peer"
              />
              <span className="w-9 h-5 bg-surface-container-highest border border-outline-variant rounded-full relative peer-checked:bg-primary-container after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:w-3.5 after:h-3.5 after:rounded-full after:bg-white after:transition-transform peer-checked:after:translate-x-4" />
            </label>

            <button
              type="button"
              onClick={() => void saveStops()}
              disabled={saving || !trip}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-primary hover:bg-on-primary-fixed-variant text-on-primary text-body-sm font-semibold disabled:opacity-60"
            >
              <span className="material-symbols-outlined text-[16px]">save</span>
              <span>{saving ? "Đang lưu..." : "Lưu lộ trình"}</span>
            </button>

            <button
              type="button"
              onClick={handleGenerateShare}
              disabled={saving || dirty || !trip}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-tertiary-container hover:bg-tertiary text-on-tertiary text-body-sm font-semibold"
            >
              <span className="material-symbols-outlined text-[16px]">share</span>
              <span>Chia sẻ tuyến đi</span>
            </button>

            <button
              type="button"
              onClick={handleDeleteTrip}
              disabled={saving || !trip}
              title="Xóa tuyến đi"
              className="w-8 h-8 rounded-lg border border-outline-variant bg-surface-container-lowest hover:bg-error-container hover:text-error flex items-center justify-center text-on-surface-variant"
            >
              <span className="material-symbols-outlined text-[18px]">delete</span>
            </button>
          </div>
        </div>
      </div>

      {/* Notices */}
      <div className="w-full px-4 md:px-8 pt-3 space-y-2">
        {metadata && (
          <form noValidate onSubmit={(event) => { event.preventDefault(); void saveMetadata(); }}>
            <fieldset disabled={saving} className="flex flex-wrap items-end gap-3 rounded-xl border border-outline-variant p-3 text-body-sm">
              <label className="grid gap-1">
                Tên chuyến đi
                <input className="rounded border border-outline-variant p-2" value={metadata.title}
                  onChange={(e) => setMetadata({ ...metadata, title: e.target.value })} />
              </label>
              <label className="grid gap-1">
                Ngày bắt đầu
                <input type="date" className="rounded border border-outline-variant p-2" value={metadata.start_date}
                  onChange={(e) => setMetadata({ ...metadata, start_date: e.target.value })} />
              </label>
              <label className="grid gap-1">
                Ngày kết thúc
                <input type="date" className="rounded border border-outline-variant p-2" value={metadata.end_date}
                  onChange={(e) => setMetadata({ ...metadata, end_date: e.target.value })} />
              </label>
              <label className="grid gap-1">
                Phương tiện
                <select className="rounded border border-outline-variant p-2" value={metadata.transport_mode}
                  onChange={(e) => setMetadata({ ...metadata, transport_mode: e.target.value as TripMetadata["transport_mode"] })}>
                  {(["CAR", "MOTORCYCLE", "WALKING"] as const).map((mode) => (
                    <option key={mode} value={mode}>{formatTransportMode(mode)}</option>
                  ))}
                </select>
              </label>
              <button className="rounded-lg bg-primary px-3 py-2 text-on-primary">Lưu thông tin</button>
              <button type="button" className="px-3 py-2" onClick={() => setMetadata(null)}>Hủy</button>
            </fieldset>
            <FieldError message={metadataError ?? undefined} />
          </form>
        )}
        {saving && <p role="status">Đang tính lại tuyến đường…</p>}
        {!saving && trip?.routing_status === "ROUTING_UNAVAILABLE" && (
          <p role="alert" className="text-error">Chưa tính được tuyến đường. Hãy thử lại bằng nút Lưu lộ trình.</p>
        )}
        {error && (
          <div role="alert" className="rounded-xl border border-error bg-error-container p-3 text-body-sm text-on-error-container">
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
            Liên kết chia sẻ (chỉ xem):{" "}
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
      ) : activeWorkspace === "knowledge" ? (
        <div className="mx-auto w-full max-w-3xl p-4">
          <DestinationKnowledge provinceCode={
            stops.every((stop) => stop.province_code === stops[0]?.province_code) ? stops[0]?.province_code : undefined
          } />
        </div>
      ) : (
        /* 3-COLUMN WORKSPACE (26% - 44% - 30%) */
        <div className="flex-1 w-full px-4 md:px-8 py-4 grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* CỘT TRÁI (3 cols ~ 25%): GỢI Ý ĐIỂM ĐẾN GOLD DB */}
          <section className="order-2 lg:order-none lg:col-span-3 bg-surface-container-lowest border border-outline-variant rounded-2xl shadow-sm flex flex-col lg:h-[calc(100vh-180px)] lg:sticky lg:top-[140px] overflow-hidden">
            <div className="p-4 border-b border-outline-variant space-y-3 shrink-0">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-body-md font-bold text-on-surface">Gợi ý điểm đến</h2>
                <span className="font-mono-sm text-primary bg-primary-fixed px-2 py-0.5 rounded">
                  {goldPool.length} địa điểm
                </span>
              </div>
              <form
                noValidate
                onSubmit={(e) => {
                  e.preventDefault();
                  const msg = validateOptionalText(searchPoi, "từ khóa tìm kiếm", 120);
                  if (msg) {
                    setSearchPoiError(msg);
                    return;
                  }
                  setSearchPoiError(undefined);
                  void loadGoldPool(searchPoi);
                }}
                className="space-y-1"
              >
                <div className="flex gap-1.5">
                  <input
                    type="text"
                    aria-label="Tìm địa điểm gợi ý"
                    value={searchPoi}
                    onChange={(e) => {
                      setSearchPoi(e.target.value);
                      if (searchPoiError) setSearchPoiError(undefined);
                    }}
                    aria-invalid={Boolean(searchPoiError)}
                    aria-describedby={searchPoiError ? "search-poi-error" : undefined}
                    placeholder="Tìm địa điểm..."
                    className={`flex-1 h-9 px-3 rounded-lg bg-white border text-body-sm ${
                      searchPoiError ? "border-error" : "border-outline-variant"
                    }`}
                  />
                  <button
                    type="submit"
                    className="h-9 px-3 rounded-lg bg-primary text-on-primary text-body-sm font-semibold"
                  >
                    Tìm
                  </button>
                </div>
                <FieldError
                  id="search-poi-error"
                  message={searchPoiError}
                  className="text-[11px] font-medium text-error"
                />
              </form>
            </div>

            <div className="flex-1 max-h-[420px] lg:max-h-none overflow-y-auto p-3 space-y-2.5">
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
                        disabled={saving || !trip}
                        className="px-2 py-1 rounded-lg bg-primary-fixed hover:bg-primary text-on-primary-fixed-variant hover:text-on-primary text-[11px] font-semibold shrink-0 transition-colors"
                      >
                        + Thêm
                      </button>
                    </div>
                    <p className="text-[11px] text-on-surface-variant mt-0.5">
                      {formatTicketPrice(poi.estimated_ticket_price_vnd)}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* CỘT GIỮA (5 cols ~ 42%): LỊCH TRÌNH THEO ĐIỂM DỪNG */}
          <section className="order-1 lg:order-none lg:col-span-5 flex flex-col space-y-3">
            {/* Quick Summary Bar */}
            <div className="px-4 py-2.5 rounded-xl bg-primary-fixed/70 border border-primary-fixed-dim text-body-sm text-on-primary-fixed-variant flex flex-wrap items-center gap-x-2.5 gap-y-1">
              <span className="font-semibold text-on-surface">{stops.length} điểm dừng</span>
              {route && <><span>•</span><span className="font-mono-md">{route.total_distance_km} km</span></>}
              {dirty && !saving && <span>Có thay đổi chưa lưu</span>}
            </div>

            <DailyWeatherStrip
              weather={weather}
              loading={weatherLoading}
              selectedDate={selectedWeatherDate}
              onSelectDate={setSelectedWeatherDate}
            />

            {stops.length === 0 ? (
              <div className="bg-surface-container-lowest border border-outline-variant rounded-2xl p-8 text-center text-on-surface-variant">
                Chưa có điểm dừng. Nhấn <b>+ Thêm</b> trong Gợi ý điểm đến để dựng lộ trình.
              </div>
            ) : (
              <div className="space-y-0">
                {stops.map((stop, idx) => {
                  const isEditing = editingIdx === idx;
                  const seg = route?.route_segments?.[idx];
                  const stopDate = getDateForDayNumber(trip?.start_date, stop.day_number || 1);
                  const stopWeather = stopDate
                    ? weather?.days?.find((d) => d.date === stopDate)
                    : undefined;
                  const showOutdoorRainAlert = Boolean(
                    stopWeather?.is_rain_warning && isOutdoorCategory(stop.category)
                  );
                  const isFilteredDimmed = Boolean(
                    selectedWeatherDate && stopDate && selectedWeatherDate !== stopDate
                  );
                  const day = stop.day_number || 1;
                  const startsDay = idx === 0 || (stops[idx - 1].day_number || 1) !== day;
                  return (
                    <Fragment key={`${stop.destination_id}-${idx}`}>
                    {startsDay && (
                      <h2 className="pt-3 pb-2 text-body-md font-bold text-primary">
                        Ngày {day}{stopDate ? ` · ${formatDate(stopDate)}` : ""}
                      </h2>
                    )}
                    {startsDay && (
                      <DayRouteLinks
                        places={stops
                          .filter((s) => (s.day_number || 1) === day)
                          .map((s) => ({ ...s, label: s.canonical_name }))}
                      />
                    )}
                    <div
                      role="group"
                      aria-label={stop.canonical_name}
                      className={isFilteredDimmed ? "opacity-55" : ""}
                      onDragOver={(event) => { if (!saving && draggingIdx.current !== null) event.preventDefault(); }}
                      onDrop={(event) => {
                        if (draggingIdx.current === null) return;
                        event.preventDefault();
                        moveStop(draggingIdx.current, idx);
                        draggingIdx.current = null;
                      }}
                    >
                      <div
                        className={`bg-surface-container-lowest rounded-2xl p-4 shadow-sm transition-all ${
                          isEditing
                            ? "border-2 border-primary-container"
                            : showOutdoorRainAlert
                              ? "border border-tertiary-fixed-dim"
                              : "border border-outline-variant"
                        }`}
                      >
                        <div className="flex flex-wrap sm:flex-nowrap items-start justify-between gap-3">
                          <div className="flex items-start gap-2.5 min-w-0">
                            <span
                              draggable={!saving && stops.length > 1}
                              title="Kéo để đổi thứ tự"
                              onDragStart={(event) => {
                                draggingIdx.current = idx;
                                event.dataTransfer.setData("text/plain", String(idx));
                                event.dataTransfer.effectAllowed = "move";
                              }}
                              onDragEnd={() => { draggingIdx.current = null; }}
                              className="cursor-grab w-7 h-7 rounded-full bg-primary-container text-white font-mono-sm font-bold flex items-center justify-center shrink-0 mt-0.5"
                            >
                              {String(idx + 1).padStart(2, "0")}
                            </span>
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono-sm font-semibold text-on-primary-fixed-variant bg-primary-fixed px-2 py-0.5 rounded-md">
                                  {stop.planned_time || "09:00"} ({stop.duration_minutes}p)
                                </span>
                                {showOutdoorRainAlert && stopWeather && (
                                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-tertiary-fixed border border-tertiary-fixed-dim text-on-tertiary-fixed-variant font-mono-sm text-[11px] font-semibold">
                                    <span className="material-symbols-outlined text-[13px]">rainy</span>
                                    <span>
                                      Dự báo mưa {stopWeather.precip_prob_pct ?? ""}%
                                    </span>
                                  </span>
                                )}
                              </div>
                              <h3 className="text-body-md font-bold text-on-surface mt-1">
                                {stop.canonical_name}
                              </h3>
                              {stop.note && !isEditing && (
                                <p className="text-body-sm text-on-surface-variant mt-1 bg-surface px-2.5 py-1 rounded-lg border border-outline-variant/60">
                                  {stop.note}
                                </p>
                              )}
                              <NavigationLinks place={{ ...stop, label: stop.canonical_name }} />
                            </div>
                          </div>

                          <div className="flex items-center gap-1 shrink-0">
                            <button
                              type="button"
                              onClick={() => handlePlanBSwap(stop.destination_id)}
                              disabled={saving || dirty}
                              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-colors ${
                                showOutdoorRainAlert
                                  ? "bg-tertiary-container text-on-tertiary hover:bg-tertiary"
                                  : "bg-tertiary-fixed border border-tertiary-fixed-dim text-on-tertiary-fixed-variant"
                              }`}
                            >
                              Đổi Plan B
                            </button>
                            <button
                              type="button"
                              onClick={() => moveStop(idx, idx - 1)}
                              disabled={saving || idx === 0}
                              aria-label={`Đưa ${stop.canonical_name} lên`}
                              className="w-7 h-7 rounded-lg text-on-surface-variant hover:bg-surface-container-low flex items-center justify-center"
                            >
                              <span className="material-symbols-outlined text-[16px]">
                                arrow_upward
                              </span>
                            </button>
                            <button
                              type="button"
                              onClick={() => moveStop(idx, idx + 1)}
                              disabled={saving || idx === stops.length - 1}
                              aria-label={`Đưa ${stop.canonical_name} xuống`}
                              className="w-7 h-7 rounded-lg text-on-surface-variant hover:bg-surface-container-low flex items-center justify-center"
                            >
                              <span className="material-symbols-outlined text-[16px]">
                                arrow_downward
                              </span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingIdx(isEditing ? null : idx)}
                              disabled={saving}
                              aria-label={`Sửa ${stop.canonical_name}`}
                              className="w-7 h-7 rounded-lg text-primary hover:bg-primary-fixed flex items-center justify-center"
                            >
                              <span className="material-symbols-outlined text-[16px]">edit</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => removeStop(idx)}
                              disabled={saving}
                              aria-label={`Bỏ ${stop.canonical_name}`}
                              className="w-7 h-7 rounded-lg text-on-surface-variant hover:text-error hover:bg-error-container flex items-center justify-center"
                            >
                              <span className="material-symbols-outlined text-[16px]">delete</span>
                            </button>
                          </div>
                        </div>

                        {isEditing && (
                          <form
                            noValidate
                            onSubmit={(e) => {
                              e.preventDefault();
                              handleApplyStopEdit(idx);
                            }}
                            className="mt-3.5 pt-3.5 border-t border-primary-fixed bg-primary-fixed/30 -mx-4 -mb-4 px-4 pb-4 rounded-b-2xl space-y-3"
                          >
                            <label className="block text-[11px] font-semibold text-on-surface-variant uppercase">
                              Ngày trong chuyến đi
                              <select
                                value={day}
                                onChange={(e) => changeStopDay(idx, Number(e.target.value))}
                                className="mt-1 block w-full h-9 px-2.5 rounded-lg border border-outline-variant bg-white text-body-sm normal-case"
                              >
                                {Array.from({ length: dayCount }, (_, i) => i + 1).map((value) => (
                                  <option key={value} value={value}>
                                    Ngày {value} · {formatDate(getDateForDayNumber(trip?.start_date, value))}
                                  </option>
                                ))}
                              </select>
                            </label>
                            <div className="grid grid-cols-2 gap-3">
                              <div>
                                <label className="block text-[11px] font-semibold text-on-surface-variant uppercase mb-1">
                                  Giờ dự kiến
                                </label>
                                <input
                                  type="text"
                                  aria-label="Giờ dự kiến"
                                  value={stop.planned_time || ""}
                                  onChange={(e) => {
                                    updateStopField(idx, { planned_time: e.target.value });
                                    if (stopErrors[idx]?.planned_time) {
                                      setStopErrors((prev) => ({
                                        ...prev,
                                        [idx]: { ...prev[idx], planned_time: undefined },
                                      }));
                                    }
                                  }}
                                  aria-invalid={Boolean(stopErrors[idx]?.planned_time)}
                                  placeholder="09:00"
                                  className={`w-full h-9 px-2.5 rounded-lg border bg-white font-mono-sm ${
                                    stopErrors[idx]?.planned_time
                                      ? "border-error"
                                      : "border-outline-variant"
                                  }`}
                                />
                                <FieldError
                                  message={stopErrors[idx]?.planned_time}
                                  className="mt-1 text-[11px] font-medium text-error"
                                />
                              </div>
                              <div>
                                <label className="block text-[11px] font-semibold text-on-surface-variant uppercase mb-1">
                                  Thời lượng (phút)
                                </label>
                                <input
                                  type="text"
                                  inputMode="numeric"
                                  aria-label="Thời lượng (phút)"
                                  value={stop.durationDraft ?? String(stop.duration_minutes)}
                                  onChange={(e) => {
                                    const raw = e.target.value;
                                    const parsed = Number(raw.trim());
                                    updateStopField(idx, {
                                      durationDraft: raw,
                                      ...(Number.isInteger(parsed) && parsed >= 5 && parsed <= 1440
                                        ? { duration_minutes: parsed }
                                        : {}),
                                    });
                                    if (stopErrors[idx]?.duration_minutes) {
                                      setStopErrors((prev) => ({
                                        ...prev,
                                        [idx]: { ...prev[idx], duration_minutes: undefined },
                                      }));
                                    }
                                  }}
                                  aria-invalid={Boolean(stopErrors[idx]?.duration_minutes)}
                                  className={`w-full h-9 px-2.5 rounded-lg border bg-white font-mono-sm ${
                                    stopErrors[idx]?.duration_minutes
                                      ? "border-error"
                                      : "border-outline-variant"
                                  }`}
                                />
                                <FieldError
                                  message={stopErrors[idx]?.duration_minutes}
                                  className="mt-1 text-[11px] font-medium text-error"
                                />
                              </div>
                            </div>
                            <div>
                              <label className="block text-[11px] font-semibold text-on-surface-variant uppercase mb-1">
                                Ghi chú cá nhân
                              </label>
                              <input
                                type="text"
                                aria-label="Ghi chú cá nhân"
                                value={stop.note || ""}
                                onChange={(e) => {
                                  updateStopField(idx, { note: e.target.value });
                                  if (stopErrors[idx]?.note) {
                                    setStopErrors((prev) => ({
                                      ...prev,
                                      [idx]: { ...prev[idx], note: undefined },
                                    }));
                                  }
                                }}
                                aria-invalid={Boolean(stopErrors[idx]?.note)}
                                placeholder="Gửi xe, vé cổng sau..."
                                className={`w-full h-9 px-3 rounded-lg border bg-white text-body-sm ${
                                  stopErrors[idx]?.note ? "border-error" : "border-outline-variant"
                                }`}
                              />
                              <FieldError
                                message={stopErrors[idx]?.note}
                                className="mt-1 text-[11px] font-medium text-error"
                              />
                            </div>
                            <div className="flex justify-end">
                              <button
                                type="submit"
                                className="px-3 py-1.5 rounded-lg bg-primary text-on-primary text-body-sm font-semibold"
                              >
                                Áp dụng
                              </button>
                            </div>
                          </form>
                        )}
                      </div>

                      {seg && (
                        <div className="flex items-center gap-2 px-6 py-2 text-[11px] text-on-surface-variant">
                          <span className="w-0.5 h-5 bg-outline-variant block ml-3" />
                          <span className="material-symbols-outlined text-[14px] text-primary-container">
                            route
                          </span>
                          <span className="font-mono-sm">
                            {seg.distance_km} km • {seg.duration_minutes} phút {seg.routing_engine === "valhalla" ? "" : " (ước tính)"}
                          </span>
                        </div>
                      )}
                    </div>
                    </Fragment>
                  );
                })}
              </div>
            )}
          </section>

          {/* CỘT PHẢI (4 cols ~ 33%): BẢN ĐỒ TƯƠNG TÁC */}
          <section className="order-3 lg:order-none lg:col-span-4 bg-surface-container-lowest border border-outline-variant rounded-2xl shadow-sm overflow-hidden lg:h-[calc(100vh-180px)] lg:sticky lg:top-[140px] h-[420px]">
            <PoiMap
              points={stops.map((s, idx) => ({
                id: s.destination_id,
                label: s.canonical_name,
                latitude: s.latitude,
                longitude: s.longitude,
                order: idx + 1,
              }))}
              route={routeOnMap(stops, route?.route_segments)}
              className="w-full h-full"
            />
          </section>
        </div>
      )}
    </div>
  );
}
