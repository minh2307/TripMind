export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  errorCode: string;
  traceId?: string;

  constructor(message: string, status: number, errorCode = "API_ERROR", traceId?: string) {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
    this.traceId = traceId;
  }
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem("tripmind_token");
}

type ApiRequest = RequestInit & { token?: string | null };

export function apiFetch(path: string, options: ApiRequest & { responseType: "blob" }): Promise<Blob>;
export function apiFetch<T>(path: string, options?: ApiRequest): Promise<T>;
export async function apiFetch<T>(
  path: string, options: ApiRequest & { responseType?: "blob" } = {}
): Promise<T | Blob> {
  const { token, headers, responseType, ...rest } = options;
  const authToken = token !== undefined ? token : getStoredToken();

  const mergedHeaders = new Headers(headers);
  if (!mergedHeaders.has("Content-Type") && rest.body && typeof rest.body === "string") {
    mergedHeaders.set("Content-Type", "application/json");
  }
  if (authToken) {
    mergedHeaders.set("Authorization", `Bearer ${authToken}`);
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...rest,
    headers: mergedHeaders,
  });
  if (res.ok && responseType === "blob") return res.blob();

  if (res.status === 204) {
    return undefined as T;
  }

  const text = await res.text();
  let data: Record<string, unknown> = {};
  try {
    data = text ? (JSON.parse(text) as Record<string, unknown>) : {};
  } catch {
    data = { detail: text };
  }

  if (!res.ok) {
    const detail =
      (typeof data.detail === "string" && data.detail) ||
      (typeof data.title === "string" && data.title) ||
      `HTTP ${res.status}`;
    const code = typeof data.error_code === "string" ? data.error_code : "HTTP_ERROR";
    const traceId = typeof data.trace_id === "string" ? data.trace_id : undefined;
    throw new ApiError(detail, res.status, code, traceId);
  }

  return data as T;
}

export function formatVnd(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "Chưa rõ";
  return `${new Intl.NumberFormat("vi-VN").format(amount)} ₫`;
}

export function formatTicketPrice(amount: number | null | undefined): string {
  return amount === 0 ? "Miễn phí" : formatVnd(amount);
}

/** ISO date to dd/mm/yyyy without going through a time zone. */
export function formatDate(value: string | null | undefined): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value ?? "");
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value ?? "";
}

export function formatOpeningHours(value: Record<string, unknown> | null | undefined): string {
  const unknown = "Chưa có dữ liệu xác minh";
  const days = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
  const labels = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"];
  if (!Array.isArray(value?.rules) || !value.rules.length || value.rules.length > 32) return unknown;
  const result: string[] = [];
  for (const rule of value.rules) {
    if (!rule || !Array.isArray(rule.days) || !rule.days.length || rule.days.length > 7
      || rule.days.some((day: unknown) => typeof day !== "string" || !days.includes(day))) return unknown;
    const indices: number[] = rule.days.map((day: string) => days.indexOf(day));
    if (new Set(indices).size !== indices.length) return unknown;
    const continuous = indices.every((day, index) => !index || day === indices[index - 1] + 1);
    const dayText = continuous && indices.length === 7 ? "Hằng ngày"
      : continuous && indices.length > 1 ? `${labels[indices[0]]}–${labels[indices[indices.length - 1]]}`
      : indices.map((day) => labels[day]).join(", ");
    if (rule.state === "closed") {
      result.push(`${dayText}: Đóng cửa`);
      continue;
    }
    if (rule.state !== "open" || !Array.isArray(rule.intervals) || !rule.intervals.length || rule.intervals.length > 8) return unknown;
    const intervals: string[] = [];
    for (const interval of rule.intervals) {
      if (!interval || typeof interval.start !== "string" || typeof interval.end !== "string"
        || !/^([01]\d|2[0-3]):[0-5]\d$/.test(interval.start)
        || !/^(([01]\d|2[0-3]):[0-5]\d|24:00)$/.test(interval.end)
        || typeof interval.ends_next_day !== "boolean") return unknown;
      intervals.push(interval.start === "00:00" && interval.end === "24:00" ? "Mở cả ngày"
        : `${interval.start}–${interval.end}${interval.ends_next_day ? " (ngày hôm sau)" : ""}`);
    }
    result.push(`${dayText}: ${intervals.join(", ")}`);
  }
  return result.join("; ");
}

export function formatTransportMode(mode: string): string {
  return ({ CAR: "Ô tô", MOTORCYCLE: "Xe máy", WALKING: "Đi bộ" } as Record<string, string>)[mode] || "Di chuyển";
}

export function saveOfflineTrip(tripId: string, payload: unknown): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(
    `tripmind_offline_trip_${tripId}`,
    JSON.stringify({ savedAt: new Date().toISOString(), data: payload })
  );
}

export function loadOfflineTrip<T>(tripId: string): { savedAt: string; data: T } | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(`tripmind_offline_trip_${tripId}`);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as { savedAt: string; data: T };
  } catch {
    return null;
  }
}

export function removeOfflineTrip(tripId: string): void {
  try {
    window.localStorage.removeItem(`tripmind_offline_trip_${tripId}`);
  } catch {
    // Storage is blocked, so there is no copy to remove.
  }
}

/** Personal copies go away on sign-out; public shared copies belong to the link, not to the account. */
export function removePersonalOfflineTrips(): void {
  for (const key of Object.keys(window.localStorage)) {
    if (key.startsWith("tripmind_offline_trip_") && !key.startsWith("tripmind_offline_trip_shared_")) {
      window.localStorage.removeItem(key);
    }
  }
}

/** Install the worker that shows saved copies without a connection; rejects when the browser cannot. */
export async function installOfflineViewer(scope: "/shared/" | "/trips/"): Promise<void> {
  if (!("serviceWorker" in navigator)) throw new Error("Service worker unavailable");
  const registration = await navigator.serviceWorker.register("/shared-sw.js", { scope });
  const installing = registration.installing ?? registration.waiting;
  if (registration.active || !installing) return;
  await new Promise<void>((resolve, reject) => {
    const checkState = () => {
      if (installing.state !== "activated" && installing.state !== "redundant") return;
      installing.removeEventListener("statechange", checkState);
      if (installing.state === "activated") resolve();
      else reject(new Error("Offline shell installation failed"));
    };
    installing.addEventListener("statechange", checkState);
    checkState();
  });
}

export async function offlineShareId(shareToken: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(shareToken));
  return `shared_${Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("")}`;
}

export interface DestinationItem {
  destination_id: string;
  canonical_name: string;
  category: string;
  latitude: number;
  longitude: number;
  province_code: string;
  administrative_unit_id?: string;
  description?: string | null;
  opening_hours_json?: Record<string, unknown> | null;
  estimated_ticket_price_vnd?: number | null;
  verification_status: string;
  data_quality_score: number;
  primary_source: string;
  is_stale?: boolean;
}

export interface AdminUnitItem {
  id: string;
  unit_code: string;
  name: string;
  level_type: string;
  sub_type: string;
  legacy_aliases?: { alias_name: string; alias_type: string }[];
  parent_id?: string | null;
}

export interface RouteSegment {
  from_destination_id: string;
  to_destination_id: string;
  from_name?: string;
  to_name?: string;
  distance_km: number | null;
  duration_minutes: number | null;
  routing_engine: string;
  routing_status?: "OK" | "ROUTING_UNAVAILABLE";
  geometry?: GeoJSON.LineString | null;
  cache_hit?: boolean;
}

export interface TripStop {
  stop_id?: string;
  destination_id: string;
  canonical_name: string;
  category: string;
  latitude: number;
  longitude: number;
  province_code: string;
  estimated_ticket_price_vnd?: number | null;
  verification_status: string;
  data_quality_score: number;
  day_number: number;
  stop_order: number;
  planned_time?: string | null;
  duration_minutes: number;
  note?: string | null;
}

export interface TripDetail {
  id: string;
  owner_user_id: string;
  title: string;
  start_date: string;
  end_date: string;
  transport_mode: "CAR" | "MOTORCYCLE" | "WALKING";
  created_at: string;
  stops: TripStop[];
  route_segments: RouteSegment[];
  total_distance_km: number | null;
  total_duration_minutes: number | null;
  routing_status?: "OK" | "ROUTING_UNAVAILABLE";
  share_links?: { id: string; expires_at: string | null; revoked_at: string | null; created_at: string }[];
  grounded_100_pct?: boolean;
}

export interface AffiliateLinkItem {
  link_id?: string;
  partner_id: string;
  partner_name: string;
  service_group: "HOTEL" | "FOOD" | "ACTIVITY" | "TRANSPORT";
  destination_id: string | null;
  itinerary_id?: string | null;
  context_token?: string;
  disclosure_label: string;
  price_notice: string;
  non_ota: boolean;
}

export interface WeatherDay {
  date: string;
  weather_code: number | null;
  condition_label: string;
  icon: string;
  temp_min_c: number | null;
  temp_max_c: number | null;
  precip_prob_pct: number | null;
  is_rain_warning: boolean;
}

export interface WeatherHourlySlot {
  time: string;
  weather_code: number | null;
  condition_label: string;
  icon: string;
  temp_c: number | null;
  precip_prob_pct: number | null;
  is_rain_warning: boolean;
}

export interface DailyWeatherResponse {
  status: "AVAILABLE" | "PARTIAL" | "OUT_OF_RANGE" | "UNAVAILABLE" | "NO_STOPS";
  source: string;
  cache_hit?: boolean;
  days: WeatherDay[];
  has_rain_warning: boolean;
  message?: string | null;
}

export interface HourlyWeatherResponse {
  status: "AVAILABLE" | "OUT_OF_RANGE" | "UNAVAILABLE";
  source: string;
  cache_hit?: boolean;
  date: string;
  slots: WeatherHourlySlot[];
  has_rain_warning: boolean;
  message?: string | null;
}

export function getDateForDayNumber(startDate: string | undefined, dayNumber: number): string | null {
  if (!startDate) return null;
  const parts = startDate.split("-").map((n) => parseInt(n, 10));
  if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) return null;
  const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2] + Math.max(0, dayNumber - 1)));
  return dt.toISOString().slice(0, 10);
}

export function isOutdoorCategory(category: string | undefined): boolean {
  return category === "BEACH" || category === "MOUNTAIN";
}
