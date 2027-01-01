"use client";

import Link from "next/link";
import { Suspense, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AdminUnitItem,
  AffiliateLinkItem,
  API_BASE_URL,
  ApiError,
  apiFetch,
  DestinationItem,
  formatTicketPrice,
  formatOpeningHours,
  getDateForDayNumber,
  RouteSegment,
  TripDetail,
  TripStop,
} from "@/lib/api";
import { normalizeAreaName } from "@/lib/guestSearch";
import { useAuth } from "@/lib/auth";
import { DestinationKnowledge } from "@/components/DestinationKnowledge";
import { PlacePhoto } from "@/components/PlacePhoto";
import { PoiMap } from "@/components/PoiMap";
import { NavigationLinks } from "@/components/NavigationLinks";
import { routeOnMap } from "@/lib/navigation";
import { photoOfPlace } from "@/lib/placePhotos";
import { FieldError } from "@/components/FieldError";
import {
  FieldErrors,
  hasValidationErrors,
  validateInt,
  validateIsoDate,
  validateOneOf,
  validateOptionalText,
  validateRequiredText,
} from "@/lib/validation";

const ISSUE_TYPES = [
  "WRONG_HOURS",
  "WRONG_PRICE",
  "CLOSED_PERMANENTLY",
  "WRONG_COORDINATES",
] as const;
const TRANSPORT_MODES = ["CAR", "MOTORCYCLE", "WALKING"] as const;

const CATEGORY_CHIPS = [
  { value: "", label: "Tất cả" },
  { value: "BEACH", label: "Biển" },
  { value: "MOUNTAIN", label: "Núi" },
  { value: "CULTURE", label: "Văn hóa" },
  { value: "FOOD", label: "Ẩm thực" },
  { value: "ENTERTAINMENT", label: "Giải trí" },
];

const CATEGORY_LABELS: Record<string, string> = {
  BEACH: "Biển",
  MOUNTAIN: "Núi",
  CULTURE: "Văn hóa",
  FOOD: "Ẩm thực",
  ENTERTAINMENT: "Giải trí",
};

interface AiPlanResult {
  transport_mode: TripDetail["transport_mode"];
  num_days?: number;
  stops: (DestinationItem & Partial<Pick<TripStop, "day_number" | "planned_time" | "duration_minutes">>)[];
  route_segments: RouteSegment[];
  plan_b_alternatives?: DestinationItem[];
  free_time_suggestions?: (DestinationItem & { distance_km?: number })[];
  feasibility?: { warnings: string[] };
}

/** Ending of the planner warning for a place without opening hours. */
const NO_HOURS = "chưa có giờ mở cửa xác minh.";

function ExploreWorkspace() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const focusedPoiId = searchParams.get("poi");
  const urlQuery = searchParams.get("q")?.trim() ?? "";
  const { token } = useAuth();

  const [provinces, setProvinces] = useState<AdminUnitItem[]>([]);
  const [pois, setPois] = useState<DestinationItem[]>([]);
  const [totalPois, setTotalPois] = useState(0);
  const [page, setPage] = useState(1);
  const poisRequestId = useRef(0);
  const poiListRef = useRef<HTMLDivElement | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [affiliateLinks, setAffiliateLinks] = useState<AffiliateLinkItem[]>([]);

  // Filters
  const [q, setQ] = useState(urlQuery);
  const [poiSearch, setPoiSearch] = useState({ keyword: urlQuery });
  const appliedUrlQuery = useRef("");
  const searchRequestId = useRef(0);
  const [resolvingArea, setResolvingArea] = useState(false);
  const [adminUnit, setAdminUnit] = useState(searchParams.get("admin_unit") || "");
  const [category, setCategory] = useState("");
  const [dqOnly, setDqOnly] = useState(false);
  const [offlineSaved, setOfflineSaved] = useState(false);
  const [loadingPois, setLoadingPois] = useState(false);

  // Left Panel Tabs
  const [activeTab, setActiveTab] = useState<"poi" | "ai" | "rag">("poi");

  // Feedback modal / inline state
  const [feedbackTargetId, setFeedbackTargetId] = useState<string | null>(null);
  const [issueType, setIssueType] = useState("WRONG_HOURS");
  const [feedbackNote, setFeedbackNote] = useState("");
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);
  const [sendingFeedback, setSendingFeedback] = useState(false);
  const feedbackAttempt = useRef<{ payload: string; key: string } | null>(null);

  // AI Planner
  const [planPrompt, setPlanPrompt] = useState("Gợi ý lịch trình Đà Nẵng - Hội An 1 ngày");
  const [planMode, setPlanMode] = useState<"CAR" | "MOTORCYCLE" | "WALKING">("CAR");
  const [planOptions, setPlanOptions] = useState({ days: "1", lat: "", lng: "", minutes: "120" });
  const [planMetadata, setPlanMetadata] = useState({ title: "", date: "" });
  const [planResult, setPlanResult] = useState<AiPlanResult | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const [planning, setPlanning] = useState(false);
  const [savingPlan, setSavingPlan] = useState(false);
  const [savePlanError, setSavePlanError] = useState<string>();

  const [searchError, setSearchError] = useState<string | undefined>(undefined);
  const [feedbackErrors, setFeedbackErrors] = useState<FieldErrors<"issueType" | "note">>({});
  const [planErrors, setPlanErrors] = useState<FieldErrors<"prompt" | "mode" | "days" | "stay">>({});

  const loadPois = useCallback(async () => {
    const requestId = ++poisRequestId.current;
    setLoadingPois(true);
    try {
      const params = new URLSearchParams({ page_size: "30", page: String(page) });
      if (poiSearch.keyword) params.set("q", poiSearch.keyword);
      if (adminUnit) params.set("admin_unit", adminUnit);
      if (category) params.set("category", category);
      if (dqOnly) params.set("min_dq_score", "80");

      const res = focusedPoiId ? {
        items: [await apiFetch<DestinationItem>(`/api/v1/destinations/${encodeURIComponent(focusedPoiId)}`)],
        total: 1,
      } : await apiFetch<{ items: DestinationItem[]; total: number }>(
        `/api/v1/destinations?${params.toString()}`
      );
      if (requestId !== poisRequestId.current) return;
      const items = res.items || [];
      setPois(items);
      setTotalPois(res.total ?? items.length);
      poiListRef.current?.scrollTo({ top: 0 });
      if (offlineSaved && !focusedPoiId && typeof window !== "undefined") {
        window.localStorage.setItem("tripmind_offline_explore_pois", JSON.stringify(items));
      }
      if (items.length && !items.some((p) => p.destination_id === selectedId)) {
        setSelectedId(items[0].destination_id);
      }
    } catch {
      if (requestId !== poisRequestId.current) return;
      if (focusedPoiId) {
        setPois([]);
        setTotalPois(0);
        return;
      }
      if (typeof window !== "undefined") {
        const cached = window.localStorage.getItem("tripmind_offline_explore_pois");
        if (cached) {
          const items = JSON.parse(cached) as DestinationItem[];
          setPois(items);
          setTotalPois(items.length);
          setPage(1);
        }
      }
    } finally {
      if (requestId === poisRequestId.current) setLoadingPois(false);
    }
  }, [poiSearch, adminUnit, category, dqOnly, offlineSaved, selectedId, page, focusedPoiId]);

  function handleSearch(event: FormEvent) {
    event.preventDefault();
    if (resolvingArea) return;
    void runSearch(q);
    // Keep the address in step, or repeating the last header search would look unchanged.
    const keyword = q.trim();
    if (!validateOptionalText(keyword, "từ khóa tìm kiếm", 120)) {
      appliedUrlQuery.current = keyword;
      router.replace(keyword ? `/explore?q=${encodeURIComponent(keyword)}` : "/explore", { scroll: false });
    }
  }

  async function runSearch(text: string, fromHeader = false) {
    const requestId = ++searchRequestId.current;
    const invalid = validateOptionalText(text, "từ khóa tìm kiếm", 120);
    setSearchError(invalid);
    if (invalid) {
      setResolvingArea(false);
      return;
    }
    const keyword = text.trim();
    setResolvingArea(true);
    let exact: AdminUnitItem | undefined;
    if (keyword) {
      try {
        const query = new URLSearchParams({ q: keyword, level_type: "PROVINCE_CITY", include_legacy_aliases: "true" });
        const result = await apiFetch<{ items: AdminUnitItem[] }>(`/api/v1/admin-units?${query}`);
        const normalized = normalizeAreaName(keyword);
        const matches = result.items.filter((unit) =>
          [unit.name, unit.unit_code, ...(unit.legacy_aliases ?? []).map((alias) => alias.alias_name)]
            .some((name) => normalizeAreaName(name) === normalized)
        );
        if (matches.length === 1) exact = matches[0];
      } catch {
        // An unavailable area resolver should not prevent searching for destinations.
      }
    }
    if (requestId !== searchRequestId.current) return;
    if (exact) {
      const chosen = exact;
      setProvinces((current) => current.some((unit) => unit.id === chosen.id) ? current : [...current, chosen]);
      setAdminUnit(chosen.unit_code);
      setActiveTab("poi");
    }
    if (fromHeader) {
      // A header search starts over; only the in-page form keeps the filters chosen beside it.
      if (!exact) setAdminUnit("");
      setCategory("");
      setDqOnly(false);
      if (keyword) setActiveTab("poi");
    }
    setPoiSearch({ keyword: exact ? "" : keyword });
    setPage(1);
    setResolvingArea(false);
  }

  // The header search lands here as ?q=, also while Explore is already open.
  useEffect(() => {
    if (appliedUrlQuery.current === urlQuery) return;
    appliedUrlQuery.current = urlQuery;
    setQ(urlQuery);
    void runSearch(urlQuery, true);
  }, [urlQuery]);

  function changePage(nextPage: number) {
    setPage(nextPage);
    poiListRef.current?.scrollTo({ top: 0 });
    poiListRef.current?.scrollIntoView({ block: "start" });
    poiListRef.current?.focus({ preventScroll: true });
  }

  useEffect(() => {
    apiFetch<{ items: AdminUnitItem[] }>("/api/v1/admin-units?level_type=PROVINCE_CITY")
      .then((res) => setProvinces(res.items || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (focusedPoiId) setActiveTab("poi");
  }, [focusedPoiId]);

  useEffect(() => {
    void loadPois();
  }, [category, dqOnly, adminUnit, page, focusedPoiId, poiSearch]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!selectedId) return;
    apiFetch<{ items: AffiliateLinkItem[] }>(
      `/api/v1/affiliate/links?destination_id=${selectedId}`
    )
      .then((res) => setAffiliateLinks(res.items || []))
      .catch(() => {});
  }, [selectedId]);

  async function handleFeedback(e: FormEvent) {
    e.preventDefault();
    if (!feedbackTargetId || sendingFeedback) return;
    setFeedbackMsg(null);
    const nextErrors: FieldErrors<"issueType" | "note"> = {
      issueType: validateOneOf(issueType, ISSUE_TYPES, "loại sai sót"),
      note: validateRequiredText(feedbackNote, "nội dung góp ý", { min: 3, max: 500 }),
    };
    if (hasValidationErrors(nextErrors)) {
      setFeedbackErrors(nextErrors);
      return;
    }
    setFeedbackErrors({});
    const body = JSON.stringify({
      issue_type: issueType,
      note: feedbackNote.trim(),
    });
    const payload = `${feedbackTargetId}:${body}`;
    if (feedbackAttempt.current?.payload !== payload) {
      feedbackAttempt.current = { payload, key: crypto.randomUUID() };
    }
    setSendingFeedback(true);
    try {
      const result = await apiFetch<{ status: string; event_id: string }>(
        `/api/v1/destinations/${feedbackTargetId}/feedback`,
        {
          method: "POST",
          headers: { "Idempotency-Key": feedbackAttempt.current.key },
          body,
        }
      );
      if (result.status === "queued" && result.event_id) {
        setFeedbackMsg("Đã gửi phản hồi vào hàng chờ kiểm duyệt.");
        feedbackAttempt.current = null;
        setFeedbackNote("");
      } else if (result.status === "pending") {
        setFeedbackMsg("Đang chờ xác nhận tiếp nhận phản hồi. Bạn có thể thử lại.");
      } else {
        setFeedbackMsg("Chưa xác nhận được phản hồi. Vui lòng thử lại.");
      }
    } catch (err) {
      setFeedbackMsg(err instanceof ApiError ? err.message : "Lỗi gửi phản hồi.");
    } finally {
      setSendingFeedback(false);
    }
  }

  async function handleAiPlan(e: FormEvent) {
    e.preventDefault();
    if (planning || savingPlan) return;
    setPlanError(null);
    const hasStay = Boolean(planOptions.lat.trim() || planOptions.lng.trim());
    const lat = Number(planOptions.lat);
    const lng = Number(planOptions.lng);
    const nextErrors: typeof planErrors = {
      prompt: validateRequiredText(planPrompt, "yêu cầu lịch trình", { min: 2, max: 1000 }),
      mode: validateOneOf(planMode, TRANSPORT_MODES, "phương tiện"),
      days: validateInt(planOptions.days, "số ngày", { min: 1, max: 14 }),
      stay: hasStay
        ? !(lat >= 8 && lat <= 23.5 && lng >= 102 && lng <= 110)
          ? "Nhập đủ vĩ độ và kinh độ nơi lưu trú tại Việt Nam."
          : validateInt(planOptions.minutes, "thời gian rảnh", { min: 30, max: 480 })
        : undefined,
    };
    if (hasValidationErrors(nextErrors)) {
      setPlanErrors(nextErrors);
      return;
    }
    setPlanErrors({});
    if (!token) {
      setPlanError("Vui lòng đăng nhập để lập lịch trình.");
      return;
    }
    setPlanning(true);
    setPlanResult(null);
    setSavePlanError(undefined);
    try {
      const res = await apiFetch<AiPlanResult>("/api/v1/demo/agent/plan", {
        method: "POST",
        body: JSON.stringify({
          prompt: planPrompt.trim(), transport_mode: planMode, num_days: Number(planOptions.days),
          ...(hasStay ? { stay_lat: lat, stay_lng: lng, free_time_minutes: Number(planOptions.minutes) } : {}),
        }),
      });
      setPlanResult(res);
    } catch (err) {
      setPlanError(err instanceof ApiError ? err.message : "Không thể lập lịch trình.");
    } finally {
      setPlanning(false);
    }
  }

  async function savePlan(event: FormEvent) {
    event.preventDefault();
    if (!planResult?.stops.length || savingPlan) return;
    const { title, date } = planMetadata;
    const error = validateRequiredText(title, "tên chuyến đi", { min: 2, max: 200 })
      || validateIsoDate(date, "ngày bắt đầu");
    setSavePlanError(error);
    if (error) return;
    setSavingPlan(true);
    try {
      const trip = await apiFetch<{ id: string }>("/api/v1/trips", {
        method: "POST",
        body: JSON.stringify({
          title: title.trim(),
          start_date: date,
          end_date: getDateForDayNumber(date, planResult.num_days ?? 1),
          transport_mode: planResult.transport_mode,
          stops: planResult.stops.map((stop, index) => ({
            destination_id: stop.destination_id,
            day_number: stop.day_number ?? 1,
            stop_order: index + 1,
            planned_time: stop.planned_time ?? null,
            duration_minutes: stop.duration_minutes ?? 60,
          })),
        }),
      });
      router.push(`/trips/${encodeURIComponent(trip.id)}`);
    } catch (err) {
      setSavePlanError(err instanceof ApiError ? err.message : "Không thể lưu chuyến đi.");
      setSavingPlan(false);
    }
  }

  const planWarnings = planResult?.feasibility?.warnings ?? [];
  const hoursWarnings = planWarnings.filter((warning) => !warning.endsWith(NO_HOURS));
  const missingHours = planWarnings.length - hoursWarnings.length;
  const selectedPoi = pois.find((p) => p.destination_id === selectedId) || null;
  const selectedPhoto = selectedPoi && photoOfPlace(selectedPoi.canonical_name, selectedPoi.province_code);
  const mapPoints =
    activeTab === "ai" && planResult?.stops?.length
      ? planResult.stops.map((s, idx) => ({
          id: s.destination_id,
          label: s.canonical_name,
          latitude: s.latitude,
          longitude: s.longitude,
          order: idx + 1,
        }))
      : pois.map((p) => ({
          id: p.destination_id,
          label: p.canonical_name,
          latitude: p.latitude,
          longitude: p.longitude,
        }));

  return (
    <div className="flex flex-col w-full">
      {/* FILTER SUB-BAR (Exact Stitch) */}
      <section className="bg-surface-container-lowest border-b border-outline-variant w-full">
        <div className="min-h-[56px] py-2 px-4 md:px-8 w-full flex flex-wrap items-center justify-between gap-3">
          {/* Search Input + Province Selector */}
          {focusedPoiId ? (
            <Link className="text-body-sm font-semibold text-primary underline" href="/explore">
              Xem tất cả địa điểm
            </Link>
          ) : <form
            noValidate
            onSubmit={handleSearch}
            className="w-full md:w-auto space-y-1"
          >
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative w-full sm:w-72 shrink-0">
                <span className="material-symbols-outlined text-[18px] text-on-surface-variant absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none">
                  search
                </span>
                <input
                  type="text"
                  aria-label="Tìm địa điểm hoặc tên khu vực"
                  value={q}
                  onChange={(e) => {
                    setQ(e.target.value);
                    if (searchError) setSearchError(undefined);
                  }}
                  aria-invalid={Boolean(searchError)}
                  aria-describedby={searchError ? "explore-search-error" : undefined}
                  placeholder="Tìm địa điểm hoặc tên khu vực..."
                  className={`w-full h-10 pl-9 pr-3 rounded-lg border bg-surface-container-lowest font-body-sm text-body-sm text-on-surface placeholder:text-on-surface-variant focus:outline-none focus:ring-2 ${
                    searchError
                      ? "border-error focus:ring-error/20 focus:border-error"
                      : "border-outline-variant focus:ring-primary-container focus:border-primary-fixed-dim"
                  }`}
                />
              </div>
              <select
                aria-label="Tỉnh hoặc thành phố"
                value={adminUnit}
                onChange={(e) => { setAdminUnit(e.target.value); setPage(1); }}
                className="h-10 px-3 rounded-lg border border-outline-variant bg-surface-container-lowest font-body-sm text-body-sm text-on-surface"
              >
                <option value="">Tất cả tỉnh, thành phố</option>
                {provinces.map((p) => (
                  <option key={p.id} value={p.unit_code}>
                    {p.name}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={loadingPois || resolvingArea}
                className="h-10 px-3.5 rounded-lg bg-primary text-on-primary font-body-sm font-semibold hover:bg-on-primary-fixed-variant"
              >
                {loadingPois || resolvingArea ? "Đang tìm…" : "Tìm"}
              </button>
            </div>
            <FieldError
              id="explore-search-error"
              message={searchError}
              className="text-xs font-medium text-error"
            />
          </form>}

          {/* Category Filter Chips */}
          <div className="flex items-center gap-1.5 overflow-x-auto py-0.5">
            {CATEGORY_CHIPS.map((chip) => {
              const active = category === chip.value;
              return (
                <button
                  key={chip.label}
                  type="button"
                  onClick={() => { setCategory(chip.value); setPage(1); }}
                  className={
                    active
                      ? "px-3 py-1.5 rounded-full font-body-sm text-body-sm font-semibold bg-primary text-on-primary transition-colors duration-150 shrink-0"
                      : "px-3 py-1.5 rounded-full font-body-sm text-body-sm border border-outline-variant bg-surface-container-lowest text-on-surface-variant hover:bg-surface-container-low hover:text-primary transition-colors duration-150 shrink-0"
                  }
                >
                  {chip.label}
                </button>
              );
            })}
          </div>

          {/* Right Pills: DQ >= 80 & Offline Mode */}
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => { setDqOnly((v) => !v); setPage(1); }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border font-mono-sm text-mono-sm transition-colors duration-150 ${
                dqOnly
                  ? "border-primary-fixed-dim bg-primary-fixed text-on-primary-fixed-variant"
                  : "border-outline-variant bg-surface-container-lowest text-on-surface-variant"
              }`}
            >
              <span className="material-symbols-outlined text-[14px]">verified</span>
              <span>Thông tin đầy đủ</span>
            </button>
            <label className="inline-flex items-center gap-2 cursor-pointer select-none">
              <span className="font-body-sm text-body-sm text-on-surface-variant">
                Lưu để xem khi mất mạng
              </span>
              <input
                type="checkbox"
                checked={offlineSaved}
                onChange={(e) => {
                  const checked = e.target.checked;
                  setOfflineSaved(checked);
                  if (checked && typeof window !== "undefined") {
                    window.localStorage.setItem(
                      "tripmind_offline_explore_pois",
                      JSON.stringify(pois)
                    );
                  }
                }}
                className="sr-only peer"
              />
              <span className="w-9 h-5 bg-surface-container-highest border border-outline-variant rounded-full relative transition-colors peer-checked:bg-primary-container after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:w-3.5 after:h-3.5 after:rounded-full after:bg-surface-container-lowest after:transition-transform peer-checked:after:translate-x-4" />
            </label>
          </div>
        </div>
      </section>

      {/* MAIN WORKSPACE: 42% LEFT PANEL / 58% RIGHT MAP */}
      <div className="flex flex-col lg:flex-row w-full lg:h-[calc(100vh-121px)] overflow-hidden">
        {/* LEFT PANEL (42%) */}
        <aside className="w-full lg:w-[42%] bg-surface-container-lowest border-r border-outline-variant flex flex-col h-full overflow-hidden">
          {/* Panel Tabs */}
          <div className="flex items-center justify-between border-b border-outline-variant px-4 md:px-6 bg-surface-container-lowest shrink-0 gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("poi")}
              className={`py-3.5 px-3 border-b-2 font-body-md text-body-md transition-colors duration-150 ${
                activeTab === "poi"
                  ? "border-primary text-primary font-semibold"
                  : "border-transparent text-on-surface-variant hover:text-primary font-medium"
              }`}
            >
              Địa điểm ({totalPois.toLocaleString("vi-VN")})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("ai")}
              className={`py-3.5 px-3 border-b-2 font-body-md text-body-md transition-colors duration-150 ${
                activeTab === "ai"
                  ? "border-primary text-primary font-semibold"
                  : "border-transparent text-on-surface-variant hover:text-primary font-medium"
              }`}
            >
              Lên lịch trình
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("rag")}
              className={`py-3.5 px-3 border-b-2 font-body-md text-body-md transition-colors duration-150 ${
                activeTab === "rag"
                  ? "border-primary text-primary font-semibold"
                  : "border-transparent text-on-surface-variant hover:text-primary font-medium"
              }`}
            >
              Hỏi đáp du lịch
            </button>
          </div>

          {/* Quick Orange Action Strip */}
          <div className="mx-4 md:mx-6 mt-4 p-3 rounded-xl bg-tertiary-fixed border border-tertiary-fixed-dim flex items-center justify-between gap-3 shrink-0">
            <div className="flex items-center gap-2.5">
              <span className="material-symbols-outlined text-[20px] text-on-tertiary-fixed-variant">
                thunderstorm
              </span>
              <span className="font-body-sm text-body-sm font-semibold text-on-tertiary-fixed">
                Gặp mưa hoặc quá tải?
              </span>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab("ai")}
              className="px-3 py-1.5 rounded-lg bg-tertiary text-on-tertiary font-body-sm text-body-sm font-semibold hover:bg-on-tertiary-fixed-variant transition-colors duration-150 shrink-0"
            >
              Tìm phương án thay thế
            </button>
          </div>

          {/* TAB 1: VERIFIED POI CARDS LIST */}
          {activeTab === "poi" && (
            <div ref={poiListRef} role="region" aria-label="Danh sách địa điểm" tabIndex={-1}
              className="flex-1 overflow-y-auto p-4 md:p-6 space-y-4 scroll-mt-48">
              {pois.length === 0 ? (
                <div className="rounded-xl border border-outline-variant bg-surface p-6 text-center text-on-surface-variant">
                  Chưa tìm thấy địa điểm phù hợp. Bạn thử đổi từ khóa hoặc bộ lọc nhé.
                </div>
              ) : (
                pois.map((poi) => {
                  const isSelected = poi.destination_id === selectedId;
                  return (
                    <article
                      key={poi.destination_id}
                      onClick={() => setSelectedId(poi.destination_id)}
                      className={`cursor-pointer rounded-xl border p-4 transition-colors duration-150 ${
                        isSelected
                          ? "border-primary-container bg-surface-container-low/50"
                          : "border-outline-variant bg-surface-container-lowest hover:border-primary-fixed-dim"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <div className="flex flex-wrap items-center gap-2 mb-1.5">
                            <span className="px-2.5 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-body-sm text-body-sm font-semibold">
                              {CATEGORY_LABELS[poi.category] || "Địa điểm"}
                            </span>
                          </div>
                          <h2 className="font-headline-sm text-headline-sm text-on-surface">
                            {poi.canonical_name}
                          </h2>
                        </div>
                        <span
                          className={`p-1.5 rounded-lg ${
                            isSelected
                              ? "text-primary bg-primary-fixed"
                              : "text-on-surface-variant"
                          }`}
                        >
                          <span className="material-symbols-outlined text-[18px]">
                            location_on
                          </span>
                        </span>
                      </div>

                      {poi.description && (
                        <p className="mt-2 text-body-sm text-on-surface-variant leading-relaxed">
                          {poi.description}
                        </p>
                      )}

                      <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-on-surface-variant font-body-sm text-body-sm">
                        <span className="inline-flex items-start gap-1">
                          <span className="material-symbols-outlined text-[15px] shrink-0">schedule</span>
                          <span>Giờ mở cửa: {formatOpeningHours(poi.opening_hours_json)}</span>
                        </span>
                        <span className="inline-flex items-center gap-1 font-mono-sm text-mono-sm">
                          <span className="material-symbols-outlined text-[15px]">confirmation_number</span>
                          <span>
                            {formatTicketPrice(poi.estimated_ticket_price_vnd)}
                          </span>
                        </span>
                      </div>

                      <div
                        className="mt-3.5 pt-3 border-t border-outline-variant flex flex-wrap items-center justify-between gap-2"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="flex items-center gap-2">
                          <Link
                            href="/trips"
                            className="px-3 py-1.5 rounded-lg bg-primary text-on-primary font-body-sm text-body-sm font-semibold hover:bg-on-primary-fixed-variant transition-colors duration-150"
                          >
                            + Thêm vào tuyến đi
                          </Link>
                          <button
                            type="button"
                            onClick={() => {
                              setFeedbackTargetId(
                                feedbackTargetId === poi.destination_id
                                  ? null
                                  : poi.destination_id
                              );
                              setFeedbackMsg(null);
                              setFeedbackErrors({});
                            }}
                            className="px-2.5 py-1.5 rounded-lg border border-outline-variant bg-surface-container-lowest text-on-surface-variant hover:text-error hover:border-error font-body-sm text-body-sm transition-colors duration-150"
                          >
                            Báo sai sót
                          </button>
                        </div>
                      </div>

                      {feedbackTargetId === poi.destination_id && (
                        <form
                          noValidate
                          onSubmit={handleFeedback}
                          onClick={(e) => e.stopPropagation()}
                          className="mt-3 p-3 rounded-lg bg-surface border border-outline-variant space-y-2"
                        >
                          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 items-start">
                            <div>
                              <select
                                aria-label="Loại sai sót"
                                value={issueType}
                                onChange={(e) => {
                                  setIssueType(e.target.value);
                                  if (feedbackErrors.issueType) {
                                    setFeedbackErrors((prev) => ({ ...prev, issueType: undefined }));
                                  }
                                }}
                                aria-invalid={Boolean(feedbackErrors.issueType)}
                                className="w-full rounded-lg border border-outline-variant px-2.5 py-1.5 text-body-sm"
                              >
                                <option value="WRONG_HOURS">Sai giờ mở cửa</option>
                                <option value="WRONG_PRICE">Sai giá vé</option>
                                <option value="CLOSED_PERMANENTLY">Đã đóng cửa</option>
                                <option value="WRONG_COORDINATES">Sai tọa độ</option>
                              </select>
                              <FieldError message={feedbackErrors.issueType} className="mt-1 text-[11px] font-medium text-error" />
                            </div>
                            <div className="sm:col-span-2">
                              <input
                                type="text"
                                aria-label="Mô tả thông tin góp ý"
                                value={feedbackNote}
                                onChange={(e) => {
                                  setFeedbackNote(e.target.value);
                                  if (feedbackErrors.note) {
                                    setFeedbackErrors((prev) => ({ ...prev, note: undefined }));
                                  }
                                }}
                                aria-invalid={Boolean(feedbackErrors.note)}
                                aria-describedby={feedbackErrors.note ? "feedback-note-error" : undefined}
                                placeholder="Mô tả thông tin bạn muốn góp ý..."
                                className={`w-full rounded-lg border px-2.5 py-1.5 text-body-sm ${
                                  feedbackErrors.note ? "border-error" : "border-outline-variant"
                                }`}
                              />
                              <FieldError
                                id="feedback-note-error"
                                message={feedbackErrors.note}
                                className="mt-1 text-[11px] font-medium text-error"
                              />
                            </div>
                          </div>
                          <div className="flex items-center justify-between gap-2">
                            <span role="status" className="text-body-sm text-primary font-medium">
                              {feedbackMsg}
                            </span>
                            <button
                              type="submit"
                              disabled={sendingFeedback}
                              className="px-3 py-1 rounded-lg bg-tertiary-container text-on-tertiary text-body-sm font-semibold shrink-0"
                            >
                              {sendingFeedback ? "Đang gửi…" : "Gửi phản hồi"}
                            </button>
                          </div>
                        </form>
                      )}

                      {isSelected && affiliateLinks.length > 0 && (
                        <div
                          onClick={(e) => e.stopPropagation()}
                          className="mt-3 pt-2.5 border-t border-outline-variant/60 flex flex-wrap items-center gap-1.5"
                        >
                          <span className="font-mono-sm text-mono-sm text-on-surface-variant mr-1">
                            Liên kết đối tác:
                          </span>
                          {affiliateLinks.map((link) => (
                            <a
                              key={link.partner_id}
                              href={`${API_BASE_URL}/api/v1/affiliate/redirect?partner_id=${link.partner_id}&destination_id=${poi.destination_id}`}
                              target="_blank"
                              rel="noreferrer"
                              className="px-2.5 py-1 rounded-full border border-outline-variant bg-surface-container-low text-on-surface-variant hover:text-primary font-body-sm text-body-sm transition-colors"
                            >
                              {({ HOTEL: "Lưu trú", FOOD: "Ăn uống", ACTIVITY: "Vé và hoạt động", TRANSPORT: "Di chuyển" } as Record<string, string>)[link.service_group] || "Dịch vụ"}: {link.partner_name}
                            </a>
                          ))}
                        </div>
                      )}
                    </article>
                  );
                })
              )}
              {totalPois > 30 && (
                <nav aria-label="Phân trang địa điểm" className="flex flex-wrap items-center justify-between gap-3 pt-2 text-body-sm">
                  <p className="text-on-surface-variant">
                    {(page - 1) * 30 + 1}–{Math.min(page * 30, totalPois)} / {totalPois.toLocaleString("vi-VN")} địa điểm
                  </p>
                  <div className="flex gap-2">
                    <button type="button" disabled={loadingPois || page === 1}
                      onClick={() => changePage(page - 1)}
                      className="rounded-lg border border-outline-variant px-3 py-2 disabled:opacity-40">
                      Trang trước
                    </button>
                    <button type="button" disabled={loadingPois || page * 30 >= totalPois}
                      onClick={() => changePage(page + 1)}
                      className="rounded-lg border border-outline-variant px-3 py-2 disabled:opacity-40">
                      Trang sau
                    </button>
                  </div>
                </nav>
              )}
            </div>
          )}

          {/* TAB 2: AI PLANNER & PLAN B */}
          {activeTab === "ai" && (
            <div className="flex-1 overflow-y-auto p-4 md:p-6 space-y-4">
              <div className="rounded-xl border border-outline-variant bg-surface-container-low p-4 space-y-3">
                <div className="flex items-center gap-2">
                  <span className="material-symbols-outlined text-[20px] text-primary">
                    auto_awesome
                  </span>
                  <h3 className="font-headline-sm text-headline-sm text-on-surface">
                    Lên lịch trình cho chuyến đi
                  </h3>
                </div>
                <p className="font-body-sm text-body-sm text-on-surface-variant">
                  Cho biết nơi bạn muốn đến và thời gian dự kiến để nhận gợi ý phù hợp.
                </p>
                <form noValidate onSubmit={handleAiPlan} className="space-y-2.5">
                  <div>
                    <input
                      type="text"
                      aria-label="Yêu cầu lịch trình"
                      value={planPrompt}
                      onChange={(e) => {
                        setPlanPrompt(e.target.value);
                        if (planErrors.prompt) setPlanErrors((prev) => ({ ...prev, prompt: undefined }));
                      }}
                      aria-invalid={Boolean(planErrors.prompt)}
                      aria-describedby={planErrors.prompt ? "plan-prompt-error" : undefined}
                      placeholder="VD: Gợi ý lịch trình Đà Nẵng - Hội An 1 ngày"
                      className={`w-full rounded-lg border bg-surface-container-lowest px-3 py-2 text-body-md ${
                        planErrors.prompt ? "border-error" : "border-outline-variant"
                      }`}
                    />
                    <FieldError
                      id="plan-prompt-error"
                      message={planErrors.prompt}
                      className="mt-1 text-xs font-medium text-error"
                    />
                  </div>
                  <label className="flex items-center gap-2 text-body-sm">
                    Số ngày
                    <input type="text" inputMode="numeric" value={planOptions.days}
                      onChange={(e) => setPlanOptions({ ...planOptions, days: e.target.value })}
                      className="w-16 rounded-lg border border-outline-variant bg-white p-2" />
                  </label>
                  <FieldError message={planErrors.days} />
                  <details className="space-y-2 text-body-sm">
                    <summary className="cursor-pointer font-semibold">Gợi ý gần nơi lưu trú</summary>
                    <div className="grid gap-2 sm:grid-cols-3">
                      {([["lat", "Vĩ độ nơi lưu trú"], ["lng", "Kinh độ nơi lưu trú"], ["minutes", "Thời gian rảnh (phút)"]] as const)
                        .map(([key, label]) => (
                          <label key={key} className="grid gap-1">
                            {label}
                            <input type="text" inputMode={key === "minutes" ? "numeric" : "decimal"}
                              value={planOptions[key]} onChange={(e) => setPlanOptions({ ...planOptions, [key]: e.target.value })}
                              className="w-full rounded-lg border border-outline-variant bg-white p-2" />
                          </label>
                        ))}
                    </div>
                  </details>
                  <FieldError message={planErrors.stay} />
                  <div className="flex gap-2 items-start">
                    <div>
                      <select
                        aria-label="Phương tiện di chuyển"
                        value={planMode}
                        onChange={(e) => {
                          setPlanMode(e.target.value as "CAR" | "MOTORCYCLE" | "WALKING");
                          if (planErrors.mode) setPlanErrors((prev) => ({ ...prev, mode: undefined }));
                        }}
                        aria-invalid={Boolean(planErrors.mode)}
                        className="rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-2 text-body-sm"
                      >
                        <option value="CAR">Ô tô</option>
                        <option value="MOTORCYCLE">Xe máy</option>
                        <option value="WALKING">Đi bộ</option>
                      </select>
                      <FieldError message={planErrors.mode} className="mt-1 text-xs font-medium text-error" />
                    </div>
                    <button
                      type="submit"
                      disabled={planning || savingPlan}
                      className="flex-1 rounded-lg bg-tertiary text-on-tertiary px-4 py-2 text-body-sm font-semibold hover:bg-on-tertiary-fixed-variant disabled:opacity-60"
                    >
                      {planning ? "Đang lập lịch trình..." : "Gợi ý lịch trình"}
                    </button>
                  </div>
                </form>

                {planError && (
                  <div role="alert" className="rounded-lg bg-error-container p-3 text-body-sm text-on-error-container">
                    {planError}
                  </div>
                )}
                <Link href="/trips" className="inline-block text-body-sm font-semibold text-primary underline">
                  Lập chuyến đi thủ công
                </Link>

                {planResult && (
                  <div className="space-y-2.5 pt-2">
                    <div className="flex items-center justify-between font-mono-sm text-on-primary-fixed-variant">
                      <span>{planResult.stops.length} điểm dừng</span>
                    </div>
                    {planResult.stops.map((s, idx) => (
                      <div
                        key={s.destination_id}
                        className="p-3 rounded-lg bg-surface-container-lowest border border-outline-variant flex items-center justify-between"
                      >
                        <div>
                          <p className="font-body-md font-semibold text-on-surface">
                            #{idx + 1} {s.canonical_name}
                          </p>
                          <p className="font-mono-sm text-on-surface-variant">
                            Ngày {s.day_number ?? 1} {s.planned_time ? `• ${s.planned_time}` : ""} • {CATEGORY_LABELS[s.category] || "Địa điểm"}
                          </p>
                        </div>
                      </div>
                    ))}
                    {(hoursWarnings.length > 0 || missingHours > 0) && (
                      <section role="status" className="space-y-1 rounded-lg border border-outline-variant bg-surface-container-lowest p-3 text-body-sm">
                        <h4 className="font-semibold">Cần kiểm tra trước khi đi</h4>
                        <ul className="list-disc pl-5">
                          {hoursWarnings.map((warning) => <li key={warning}>{warning}</li>)}
                          {missingHours > 0 && <li>{missingHours} điểm chưa có giờ mở cửa xác minh. Hãy gọi hoặc xem lại giờ trước khi đến.</li>}
                        </ul>
                      </section>
                    )}
                    {Boolean(planResult.stops.length && planResult.plan_b_alternatives?.length) && (
                      <section className="space-y-2 text-body-sm">
                        <h4 className="font-semibold">Điểm thay thế cho điểm dừng đầu tiên</h4>
                        {planResult.plan_b_alternatives?.map((alternative) => (
                          <button key={alternative.destination_id} type="button" disabled={savingPlan}
                            onClick={() => {
                              const { canonical_name, day_number, planned_time, duration_minutes } = planResult.stops[0];
                              const kept = planResult.feasibility?.warnings.filter((warning) => !warning.startsWith(`${canonical_name}:`)) ?? [];
                              const added = alternative.opening_hours_json
                                ? `${alternative.canonical_name}: chưa đối chiếu giờ mở cửa với giờ ghé.`
                                : `${alternative.canonical_name}: ${NO_HOURS}`;
                              setPlanResult({
                                ...planResult, route_segments: [], feasibility: { warnings: [...kept, added] },
                                stops: [{ ...alternative, day_number, planned_time, duration_minutes }, ...planResult.stops.slice(1)],
                              });
                            }}
                            className="block rounded-lg border border-outline-variant px-2 py-1 text-primary">
                            Thay điểm đầu bằng {alternative.canonical_name}
                          </button>
                        ))}
                      </section>
                    )}
                    {Boolean(planResult.free_time_suggestions?.length) && (
                      <section className="space-y-1 text-body-sm">
                        <h4 className="font-semibold">Điểm ghé trong thời gian rảnh</h4>
                        <ul className="list-disc pl-5">
                          {planResult.free_time_suggestions?.map((stop) => (
                            <li key={stop.destination_id}>
                              <Link className="text-primary underline" href={`/explore?poi=${encodeURIComponent(stop.destination_id)}`}>
                                {stop.canonical_name}
                              </Link>
                              {stop.distance_km == null ? "" : ` • ${stop.distance_km} km`}
                            </li>
                          ))}
                        </ul>
                      </section>
                    )}
                    {planResult.stops.length > 0 && (
                      <form noValidate onSubmit={savePlan} className="space-y-2 rounded-lg border border-outline-variant p-3 text-body-sm">
                        <label className="grid gap-1">
                          Tên chuyến đi
                          <input value={planMetadata.title} onChange={(e) => setPlanMetadata({ ...planMetadata, title: e.target.value })}
                            className="rounded-lg border border-outline-variant bg-white p-2" />
                        </label>
                        <label className="grid gap-1">
                          Ngày bắt đầu
                          <input type="date" value={planMetadata.date} onChange={(e) => setPlanMetadata({ ...planMetadata, date: e.target.value })}
                            className="rounded-lg border border-outline-variant bg-white p-2" />
                        </label>
                        <FieldError message={savePlanError} />
                        <button type="submit" disabled={savingPlan}
                          className="rounded-lg bg-primary px-3 py-2 font-semibold text-on-primary">
                          {savingPlan ? "Đang lưu…" : "Lưu và mở chuyến đi"}
                        </button>
                      </form>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 3: AI RAG KNOWLEDGE (M9) */}
          {activeTab === "rag" && (
            <div className="flex-1 overflow-y-auto p-4 md:p-6">
              <DestinationKnowledge provinceCode={adminUnit || selectedPoi?.province_code}
                initialQuestion="Đà Nẵng có điểm văn hóa hoặc biển nào nổi bật?" />
            </div>
          )}
        </aside>

        {/* RIGHT PANEL (58%): INTERACTIVE MAPLIBRE GL MAP + FLOATING CARD */}
        <section className="w-full lg:w-[58%] relative h-[520px] lg:h-full bg-surface-container-low overflow-hidden">
          <PoiMap
            points={mapPoints}
            selectedId={selectedId}
            onSelect={(id) => setSelectedId(id)}
            route={activeTab === "ai" && planResult ? routeOnMap(planResult.stops, planResult.route_segments) : undefined}
            className="w-full h-full"
          />

          {/* Floating Selected POI Card over Map (Stitch) */}
          {selectedPoi && (
            <div className="absolute bottom-5 left-5 right-5 sm:right-auto sm:w-96 z-20 rounded-xl border border-outline-variant bg-surface-container-lowest p-4 shadow-sm">
              {selectedPhoto && (
                <div className="relative mb-3 h-36 overflow-hidden rounded-lg bg-surface-container">
                  <PlacePhoto photo={selectedPhoto} />
                </div>
              )}
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="inline-block px-2 py-0.5 rounded-full bg-tertiary-fixed text-on-tertiary-fixed-variant font-body-sm text-body-sm font-semibold mb-1">
                    Đang chọn trên bản đồ
                  </span>
                  <h3 className="font-headline-sm text-headline-sm text-on-surface">
                    {selectedPoi.canonical_name}
                  </h3>
                </div>
              </div>
              <NavigationLinks key={selectedPoi.destination_id} place={{ ...selectedPoi, label: selectedPoi.canonical_name }} />
              <div className="mt-2 pt-3 border-t border-outline-variant flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => setActiveTab("rag")}
                  className="px-3 py-1.5 rounded-lg border border-outline-variant bg-surface-container-lowest text-on-surface hover:bg-surface-container-low font-body-sm text-body-sm font-medium transition-colors duration-150"
                >
                  Hỏi về khu vực này
                </button>
                <Link
                  href="/trips"
                  className="px-3.5 py-1.5 rounded-lg bg-primary text-on-primary font-body-sm text-body-sm font-semibold hover:bg-on-primary-fixed-variant transition-colors duration-150"
                >
                  Tạo tuyến đi
                </Link>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

export default function ExplorePage() {
  return (
    <Suspense fallback={<div className="p-10 text-center text-sm">Đang tải bản đồ...</div>}>
      <ExploreWorkspace />
    </Suspense>
  );
}
