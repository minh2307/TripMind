/** API shapes, kept in step with apps/web/src/lib/api.ts and specs/openapi/gold-data-api.v1.yaml. */

export interface LineStringGeometry {
  type: "LineString";
  coordinates: number[][];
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
  geometry?: LineStringGeometry | null;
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

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
  role: string;
}

export interface AuthResponse {
  access_token: string;
  role: string;
  user: AuthUser;
}

export interface TripRow {
  id: string;
  title: string;
  start_date: string;
  end_date: string;
  transport_mode: string;
  stop_count: number;
  active_share_count: number;
  cover_province_code?: string | null;
}

export type TripRoute = Pick<
  TripDetail,
  "stops" | "route_segments" | "total_distance_km" | "total_duration_minutes" | "routing_status" | "grounded_100_pct"
>;

export interface AiPlanResult {
  transport_mode: TripDetail["transport_mode"];
  num_days?: number;
  stops: (DestinationItem & Partial<Pick<TripStop, "day_number" | "planned_time" | "duration_minutes">>)[];
  route_segments: RouteSegment[];
  plan_b_alternatives?: DestinationItem[];
  feasibility?: { warnings: string[] };
}

export interface KnowledgeCitation {
  destination_id: string;
  canonical_name: string;
  province_code?: string;
  source_name?: string;
}

export interface KnowledgeQueryResponse {
  answer: string;
  grounded: boolean;
  refused_out_of_scope?: boolean;
  citations: KnowledgeCitation[];
  latency_ms?: number;
}

export interface SharedTripPayload {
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
  active_stops_json?: {
    destination_id: string;
    canonical_name: string;
    category?: string;
    latitude?: number;
    longitude?: number;
    time_slot?: string;
    note?: string;
  }[];
  pickup_pin_label?: string | null;
  pickup_pin_lat?: number | null;
  pickup_pin_lng?: number | null;
  meeting_time_text?: string | null;
  checklist_json?: { label: string; done: boolean }[];
  expires_at?: string | null;
  share_expires_at?: string | null;
}
