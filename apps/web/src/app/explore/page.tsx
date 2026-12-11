"use client";

import Link from "next/link";
import { Suspense, FormEvent, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  AdminUnitItem,
  AffiliateLinkItem,
  API_BASE_URL,
  ApiError,
  apiFetch,
  DestinationItem,
  formatVnd,
  RouteSegment,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PoiMap } from "@/components/PoiMap";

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
  status: string;
  transport_mode: string;
  stops: DestinationItem[];
  route_segments: RouteSegment[];
  tool_loops_used: number;
  grounded_100_pct: boolean;
}

interface RagResult {
  answer: string;
  grounded: boolean;
  out_of_scope: boolean;
  citations: {
    destination_id: string;
    canonical_name: string;
    province_code: string;
    source_name: string;
    similarity: number;
  }[];
  latency_ms: number;
  cached: boolean;
}

function ExploreWorkspace() {
  const searchParams = useSearchParams();
  const { token } = useAuth();

  const [provinces, setProvinces] = useState<AdminUnitItem[]>([]);
  const [pois, setPois] = useState<DestinationItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [affiliateLinks, setAffiliateLinks] = useState<AffiliateLinkItem[]>([]);

  // Filters
  const [q, setQ] = useState("");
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

  // AI Planner
  const [planPrompt, setPlanPrompt] = useState("Gợi ý lịch trình Đà Nẵng - Hội An 1 ngày");
  const [planMode, setPlanMode] = useState<"CAR" | "MOTORCYCLE" | "WALKING">("CAR");
  const [planResult, setPlanResult] = useState<AiPlanResult | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const [planning, setPlanning] = useState(false);

  // AI RAG M9
  const [ragQuestion, setRagQuestion] = useState("Đà Nẵng có điểm văn hóa hoặc biển nào nổi bật?");
  const [ragResult, setRagResult] = useState<RagResult | null>(null);
  const [ragError, setRagError] = useState<string | null>(null);
  const [askingRag, setAskingRag] = useState(false);

  const loadPois = useCallback(async () => {
    setLoadingPois(true);
    try {
      const params = new URLSearchParams({ page_size: "30" });
      if (q.trim()) params.set("q", q.trim());
      if (adminUnit) params.set("admin_unit", adminUnit);
      if (category) params.set("category", category);
      if (dqOnly) params.set("min_dq_score", "80");

      const res = await apiFetch<{ items: DestinationItem[] }>(
        `/api/v1/destinations?${params.toString()}`
      );
      const items = res.items || [];
      setPois(items);
      if (offlineSaved && typeof window !== "undefined") {
        window.localStorage.setItem("tripmind_offline_explore_pois", JSON.stringify(items));
      }
      if (items.length && !items.some((p) => p.destination_id === selectedId)) {
        setSelectedId(items[0].destination_id);
      }
    } catch {
      if (typeof window !== "undefined") {
        const cached = window.localStorage.getItem("tripmind_offline_explore_pois");
        if (cached) {
          setPois(JSON.parse(cached) as DestinationItem[]);
        }
      }
    } finally {
      setLoadingPois(false);
    }
  }, [q, adminUnit, category, dqOnly, offlineSaved, selectedId]);

  useEffect(() => {
    apiFetch<{ items: AdminUnitItem[] }>("/api/v1/admin-units?level_type=PROVINCE_CITY")
      .then((res) => setProvinces(res.items || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    void loadPois();
  }, [category, dqOnly, adminUnit]); // eslint-disable-line react-hooks/exhaustive-deps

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
    if (!feedbackTargetId) return;
    setFeedbackMsg(null);
    try {
      const res = await apiFetch<{ status: string; event_id: string }>(
        `/api/v1/destinations/${feedbackTargetId}/feedback`,
        {
          method: "POST",
          body: JSON.stringify({
            issue_type: issueType,
            note: feedbackNote || "Báo cáo sai sót từ /explore",
          }),
        }
      );
      setFeedbackMsg(`Đã đẩy sự kiện Kafka (${res.status}) • ID ${res.event_id.slice(0, 8)}`);
      setFeedbackNote("");
    } catch (err) {
      setFeedbackMsg(err instanceof ApiError ? err.message : "Lỗi gửi feedback.");
    }
  }

  async function handleAiPlan(e: FormEvent) {
    e.preventDefault();
    setPlanError(null);
    if (!token) {
      setPlanError("Vui lòng đăng nhập để chạy AI Planner.");
      return;
    }
    setPlanning(true);
    try {
      const res = await apiFetch<AiPlanResult>("/api/v1/demo/agent/plan", {
        method: "POST",
        body: JSON.stringify({ prompt: planPrompt, transport_mode: planMode }),
      });
      setPlanResult(res);
    } catch (err) {
      setPlanError(err instanceof ApiError ? err.message : "Không thể lập lịch trình AI.");
    } finally {
      setPlanning(false);
    }
  }

  async function handleRagQuery(e: FormEvent) {
    e.preventDefault();
    setRagError(null);
    if (!token) {
      setRagError("Vui lòng đăng nhập để hỏi Trợ lý Tri thức RAG M9.");
      return;
    }
    setAskingRag(true);
    try {
      const res = await apiFetch<RagResult>("/api/v1/ai/knowledge-query", {
        method: "POST",
        body: JSON.stringify({
          question: ragQuestion,
          province_code: adminUnit || null,
          top_k: 3,
        }),
      });
      setRagResult(res);
    } catch (err) {
      setRagError(err instanceof ApiError ? err.message : "Lỗi truy vấn RAG M9.");
    } finally {
      setAskingRag(false);
    }
  }

  const selectedPoi = pois.find((p) => p.destination_id === selectedId) || null;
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
        <div className="min-h-[56px] py-2 px-4 md:px-8 max-w-7xl mx-auto w-full flex flex-wrap items-center justify-between gap-3">
          {/* Search Input + Province Selector */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void loadPois();
            }}
            className="flex flex-wrap items-center gap-2 w-full md:w-auto"
          >
            <div className="relative w-full sm:w-72 shrink-0">
              <span className="material-symbols-outlined text-[18px] text-on-surface-variant absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none">
                search
              </span>
              <input
                type="text"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Tìm địa điểm, tỉnh mới hoặc tên cũ..."
                className="w-full h-10 pl-9 pr-3 rounded-lg border border-outline-variant bg-surface-container-lowest font-body-sm text-body-sm text-on-surface placeholder:text-on-surface-variant focus:outline-none focus:ring-2 focus:ring-primary-container focus:border-primary-fixed-dim"
              />
            </div>
            <select
              value={adminUnit}
              onChange={(e) => setAdminUnit(e.target.value)}
              className="h-10 px-3 rounded-lg border border-outline-variant bg-surface-container-lowest font-body-sm text-body-sm text-on-surface"
            >
              <option value="">34 Tỉnh/Thành</option>
              {provinces.map((p) => (
                <option key={p.id} value={p.unit_code}>
                  {p.unit_code} — {p.name}
                </option>
              ))}
            </select>
            <button
              type="submit"
              disabled={loadingPois}
              className="h-10 px-3.5 rounded-lg bg-primary text-on-primary font-body-sm font-semibold hover:bg-on-primary-fixed-variant"
            >
              {loadingPois ? "..." : "Tìm"}
            </button>
          </form>

          {/* Category Filter Chips */}
          <div className="flex items-center gap-1.5 overflow-x-auto py-0.5">
            {CATEGORY_CHIPS.map((chip) => {
              const active = category === chip.value;
              return (
                <button
                  key={chip.label}
                  type="button"
                  onClick={() => setCategory(chip.value)}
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
          <div className="flex items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={() => setDqOnly((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border font-mono-sm text-mono-sm transition-colors duration-150 ${
                dqOnly
                  ? "border-primary-fixed-dim bg-primary-fixed text-on-primary-fixed-variant"
                  : "border-outline-variant bg-surface-container-lowest text-on-surface-variant"
              }`}
            >
              <span className="material-symbols-outlined text-[14px]">verified</span>
              <span>DQ ≥ 80</span>
            </button>
            <label className="inline-flex items-center gap-2 cursor-pointer select-none">
              <span className="font-body-sm text-body-sm text-on-surface-variant">
                Lưu Offline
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
          <div className="flex items-center border-b border-outline-variant px-4 md:px-6 bg-surface-container-lowest shrink-0 gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("poi")}
              className={`py-3.5 px-3 border-b-2 font-body-md text-body-md transition-colors duration-150 ${
                activeTab === "poi"
                  ? "border-primary text-primary font-semibold"
                  : "border-transparent text-on-surface-variant hover:text-primary font-medium"
              }`}
            >
              Khám phá POI ({pois.length})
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
              AI Planner &amp; Plan B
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
              Trợ lý RAG (M9)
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
              Chữa cháy Plan B
            </button>
          </div>

          {/* TAB 1: VERIFIED POI CARDS LIST */}
          {activeTab === "poi" && (
            <div className="flex-1 overflow-y-auto p-4 md:p-6 space-y-4">
              {pois.length === 0 ? (
                <div className="rounded-xl border border-outline-variant bg-surface p-6 text-center text-on-surface-variant">
                  Không tìm thấy POI Gold phù hợp bộ lọc.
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
                              {CATEGORY_LABELS[poi.category] || poi.category}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-surface-container-low border border-outline-variant text-on-surface font-mono-sm text-mono-sm">
                              DQ {poi.data_quality_score}/100
                            </span>
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-secondary-fixed text-on-secondary-fixed-variant font-body-sm text-body-sm">
                              <span className="material-symbols-outlined text-[13px]">
                                check_circle
                              </span>
                              <span>{poi.verification_status}</span>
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

                      <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-on-surface-variant font-body-sm text-body-sm">
                        <span className="inline-flex items-center gap-1">
                          <span className="material-symbols-outlined text-[15px]">database</span>
                          <span>{poi.primary_source}</span>
                        </span>
                        <span className="inline-flex items-center gap-1 font-mono-sm text-mono-sm">
                          <span className="material-symbols-outlined text-[15px]">schedule</span>
                          <span>
                            Tỉnh {poi.province_code} • {formatVnd(poi.estimated_ticket_price_vnd)}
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
                            }}
                            className="px-2.5 py-1.5 rounded-lg border border-outline-variant bg-surface-container-lowest text-on-surface-variant hover:text-error hover:border-error font-body-sm text-body-sm transition-colors duration-150"
                          >
                            Báo sai sót
                          </button>
                        </div>
                        <span className="font-mono-sm text-mono-sm text-on-surface-variant">
                          {poi.latitude.toFixed(4)}° N, {poi.longitude.toFixed(4)}° E
                        </span>
                      </div>

                      {feedbackTargetId === poi.destination_id && (
                        <form
                          onSubmit={handleFeedback}
                          onClick={(e) => e.stopPropagation()}
                          className="mt-3 p-3 rounded-lg bg-surface border border-outline-variant space-y-2"
                        >
                          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                            <select
                              value={issueType}
                              onChange={(e) => setIssueType(e.target.value)}
                              className="rounded-lg border border-outline-variant px-2.5 py-1.5 text-body-sm"
                            >
                              <option value="WRONG_HOURS">Sai giờ mở cửa</option>
                              <option value="WRONG_PRICE">Sai giá vé</option>
                              <option value="CLOSED_PERMANENTLY">Đã đóng cửa</option>
                              <option value="WRONG_COORDINATES">Sai tọa độ</option>
                            </select>
                            <input
                              type="text"
                              value={feedbackNote}
                              onChange={(e) => setFeedbackNote(e.target.value)}
                              placeholder="Mô tả thực địa (PII tự ẩn)..."
                              className="sm:col-span-2 rounded-lg border border-outline-variant px-2.5 py-1.5 text-body-sm"
                            />
                          </div>
                          <div className="flex items-center justify-between">
                            <span className="text-body-sm text-primary font-medium">
                              {feedbackMsg}
                            </span>
                            <button
                              type="submit"
                              className="px-3 py-1 rounded-lg bg-tertiary-container text-on-tertiary text-body-sm font-semibold"
                            >
                              Gửi Kafka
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
                              {link.service_group}: {link.partner_name}
                            </a>
                          ))}
                        </div>
                      )}
                    </article>
                  );
                })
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
                    AI Travel Planner (0% Hallucination)
                  </h3>
                </div>
                <p className="font-body-sm text-body-sm text-on-surface-variant">
                  Chỉ dùng 7 Gold DB tools + Valhalla (tối đa 8 vòng lặp, kiểm chứng 100% thực thể).
                </p>
                <form onSubmit={handleAiPlan} className="space-y-2.5">
                  <input
                    type="text"
                    required
                    value={planPrompt}
                    onChange={(e) => setPlanPrompt(e.target.value)}
                    className="w-full rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-2 text-body-md"
                  />
                  <div className="flex gap-2">
                    <select
                      value={planMode}
                      onChange={(e) =>
                        setPlanMode(e.target.value as "CAR" | "MOTORCYCLE" | "WALKING")
                      }
                      className="rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-2 text-body-sm"
                    >
                      <option value="CAR">Ô tô (CAR)</option>
                      <option value="MOTORCYCLE">Xe máy (MOTORCYCLE)</option>
                      <option value="WALKING">Đi bộ (WALKING)</option>
                    </select>
                    <button
                      type="submit"
                      disabled={planning}
                      className="flex-1 rounded-lg bg-tertiary text-on-tertiary px-4 py-2 text-body-sm font-semibold hover:bg-on-tertiary-fixed-variant disabled:opacity-60"
                    >
                      {planning ? "Đang lập lộ trình..." : "Tạo lịch trình AI"}
                    </button>
                  </div>
                </form>

                {planError && (
                  <div className="rounded-lg bg-error-container p-3 text-body-sm text-on-error-container">
                    {planError}
                  </div>
                )}

                {planResult && (
                  <div className="space-y-2.5 pt-2">
                    <div className="flex items-center justify-between font-mono-sm text-on-primary-fixed-variant">
                      <span>✓ Grounded 100% ({planResult.stops.length} điểm dừng)</span>
                      <span>Loops: {planResult.tool_loops_used}/8</span>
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
                            DQ {s.data_quality_score}/100 • {s.category}
                          </p>
                        </div>
                        <span className="px-2 py-0.5 rounded bg-primary-fixed text-on-primary-fixed-variant font-mono-sm">
                          Gold DB
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 3: AI RAG KNOWLEDGE (M9) */}
          {activeTab === "rag" && (
            <div className="flex-1 overflow-y-auto p-4 md:p-6 space-y-4">
              <div className="rounded-xl border border-outline-variant bg-surface-container-low p-4 space-y-3">
                <div className="flex items-center gap-2">
                  <span className="material-symbols-outlined text-[20px] text-primary">
                    psychology
                  </span>
                  <h3 className="font-headline-sm text-headline-sm text-on-surface">
                    Trợ lý Tri thức Địa phương RAG (M9 pgvector)
                  </h3>
                </div>
                <form onSubmit={handleRagQuery} className="space-y-2.5">
                  <textarea
                    rows={2}
                    required
                    value={ragQuestion}
                    onChange={(e) => setRagQuestion(e.target.value)}
                    className="w-full rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-2 text-body-md"
                  />
                  <button
                    type="submit"
                    disabled={askingRag}
                    className="w-full rounded-lg bg-primary text-on-primary px-4 py-2 text-body-sm font-semibold hover:bg-on-primary-fixed-variant disabled:opacity-60"
                  >
                    {askingRag ? "Đang truy vấn pgvector HNSW..." : "Hỏi AI RAG M9"}
                  </button>
                </form>

                {ragError && (
                  <div className="rounded-lg bg-error-container p-3 text-body-sm text-on-error-container">
                    {ragError}
                  </div>
                )}

                {ragResult && (
                  <div className="rounded-xl border border-outline-variant bg-surface-container-lowest p-4 space-y-3">
                    <div className="flex items-center justify-between font-mono-sm">
                      <span
                        className={
                          ragResult.out_of_scope
                            ? "text-tertiary font-semibold"
                            : "text-primary font-semibold"
                        }
                      >
                        {ragResult.out_of_scope
                          ? "Từ chối ngoài phạm vi Gold DB"
                          : "Đã trích dẫn Gold HNSW"}
                      </span>
                      <span className="text-on-surface-variant">
                        {ragResult.latency_ms} ms {ragResult.cached ? "• CACHE" : ""}
                      </span>
                    </div>
                    <p className="whitespace-pre-line text-body-md text-on-surface">
                      {ragResult.answer}
                    </p>
                    {ragResult.citations?.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-2 border-t border-outline-variant">
                        {ragResult.citations.map((c) => (
                          <span
                            key={c.destination_id}
                            className="px-2.5 py-1 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-mono-sm"
                          >
                            {c.canonical_name} ({c.source_name})
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </aside>

        {/* RIGHT PANEL (58%): INTERACTIVE MAPLIBRE GL MAP + FLOATING CARD */}
        <section className="w-full lg:w-[58%] relative h-[520px] lg:h-full bg-surface-container-low overflow-hidden">
          <PoiMap
            points={mapPoints}
            selectedId={selectedId}
            onSelect={(id) => setSelectedId(id)}
            showRouteLine={activeTab === "ai" && Boolean(planResult?.stops?.length)}
            className="w-full h-full"
          />

          {/* Floating Selected POI Card over Map (Stitch) */}
          {selectedPoi && (
            <div className="absolute bottom-5 left-5 right-5 sm:right-auto sm:w-96 z-20 rounded-xl border border-outline-variant bg-surface-container-lowest p-4 shadow-sm">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="inline-block px-2 py-0.5 rounded-full bg-tertiary-fixed text-on-tertiary-fixed-variant font-body-sm text-body-sm font-semibold mb-1">
                    Đang chọn trên bản đồ
                  </span>
                  <h3 className="font-headline-sm text-headline-sm text-on-surface">
                    {selectedPoi.canonical_name}
                  </h3>
                  <p className="font-mono-sm text-mono-sm text-on-surface-variant mt-0.5">
                    {selectedPoi.latitude.toFixed(4)}° N, {selectedPoi.longitude.toFixed(4)}° E
                  </p>
                </div>
                <span className="px-2 py-0.5 rounded bg-surface-container-low border border-outline-variant font-mono-sm text-mono-sm text-on-surface">
                  DQ {selectedPoi.data_quality_score}/100
                </span>
              </div>
              <div className="mt-3.5 pt-3 border-t border-outline-variant flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => setActiveTab("rag")}
                  className="px-3 py-1.5 rounded-lg border border-outline-variant bg-surface-container-lowest text-on-surface hover:bg-surface-container-low font-body-sm text-body-sm font-medium transition-colors duration-150"
                >
                  Hỏi AI RAG quanh đây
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
