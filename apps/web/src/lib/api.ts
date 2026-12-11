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

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { token?: string | null } = {}
): Promise<T> {
  const { token, headers, ...rest } = options;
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
  if (amount === null || amount === undefined) return "Miễn phí / Chưa rõ";
  return `${new Intl.NumberFormat("vi-VN").format(amount)} ₫`;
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
}

export interface RouteSegment {
  from_destination_id: string;
  to_destination_id: string;
  from_name?: string;
  to_name?: string;
  distance_km: number;
  duration_minutes: number;
  routing_engine: string;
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
  total_distance_km: number;
  total_duration_minutes: number;
  share_links?: { id: string; expires_at: string | null; revoked_at: string | null; created_at: string }[];
  grounded_100_pct?: boolean;
}

export interface AffiliateLinkItem {
  partner_id: string;
  partner_name: string;
  service_group: "HOTEL" | "FOOD" | "ACTIVITY" | "TRANSPORT";
  destination_id: string | null;
  disclosure_label: string;
  price_notice: string;
  non_ota: boolean;
}
