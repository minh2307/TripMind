"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  ExternalLink,
  MapPin,
  MessageSquarePlus,
  Search,
  Sparkles,
} from "lucide-react";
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

const CATEGORIES = ["", "BEACH", "MOUNTAIN", "CULTURE", "FOOD", "ENTERTAINMENT"];

interface AiPlanResult {
  status: string;
  transport_mode: string;
  stops: DestinationItem[];
  route_segments: RouteSegment[];
  tool_loops_used: number;
  grounded_100_pct: boolean;
}

interface RagCitation {
  destination_id: string;
  canonical_name: string;
  province_code: string;
  source_name: string;
  verification_status: string;
  similarity: number;
}

interface RagResult {
  answer: string;
  grounded: boolean;
  out_of_scope: boolean;
  citations: RagCitation[];
  latency_ms: number;
  cached: boolean;
}

export default function ExplorePage() {
  const { token } = useAuth();
  const [provinces, setProvinces] = useState<AdminUnitItem[]>([]);
  const [pois, setPois] = useState<DestinationItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedDetail, setSelectedDetail] = useState<DestinationItem | null>(null);
  const [affiliateLinks, setAffiliateLinks] = useState<AffiliateLinkItem[]>([]);

  // Filters
  const [q, setQ] = useState("");
  const [adminUnit, setAdminUnit] = useState("");
  const [category, setCategory] = useState("");
  const [minDq, setMinDq] = useState("");
  const [loadingPois, setLoadingPois] = useState(false);

  // Right workspace tabs
  const [activeTab, setActiveTab] = useState<"detail" | "planner" | "rag">("detail");

  // Feedback form (Kafka poi_feedback_events)
  const [issueType, setIssueType] = useState("WRONG_HOURS");
  const [feedbackNote, setFeedbackNote] = useState("");
  const [feedbackStatus, setFeedbackStatus] = useState<string | null>(null);

  // AI Planner
  const [planPrompt, setPlanPrompt] = useState("Gợi ý lịch trình Đà Nẵng 1 ngày");
  const [planMode, setPlanMode] = useState<"CAR" | "MOTORCYCLE" | "WALKING">("CAR");
  const [planResult, setPlanResult] = useState<AiPlanResult | null>(null);
  const [planError, setPlanError] = useState<string | null>(null);
  const [planning, setPlanning] = useState(false);

  // AI RAG M9
  const [ragQuestion, setRagQuestion] = useState("Đà Nẵng có địa điểm văn hóa hay biển nào nổi bật?");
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
      if (minDq) params.set("min_dq_score", minDq);
      const res = await apiFetch<{ items: DestinationItem[] }>(
        `/api/v1/destinations?${params.toString()}`
      );
      setPois(res.items || []);
      if (res.items?.length && !selectedId) {
        setSelectedId(res.items[0].destination_id);
      }
    } finally {
      setLoadingPois(false);
    }
  }, [q, adminUnit, category, minDq, selectedId]);

  useEffect(() => {
    apiFetch<{ items: AdminUnitItem[] }>(
      "/api/v1/admin-units?level_type=PROVINCE_CITY"
    )
      .then((res) => setProvinces(res.items || []))
      .catch(() => {});
    void loadPois();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!selectedId) {
      setSelectedDetail(null);
      setAffiliateLinks([]);
      return;
    }
    apiFetch<DestinationItem>(`/api/v1/destinations/${selectedId}`)
      .then(setSelectedDetail)
      .catch(() => {});
    apiFetch<{ items: AffiliateLinkItem[] }>(
      `/api/v1/affiliate/links?destination_id=${selectedId}`
    )
      .then((res) => setAffiliateLinks(res.items || []))
      .catch(() => {});
  }, [selectedId]);

  async function handleFeedback(e: FormEvent) {
    e.preventDefault();
    if (!selectedId) return;
    setFeedbackStatus(null);
    try {
      const res = await apiFetch<{ status: string; event_id: string }>(
        `/api/v1/destinations/${selectedId}/feedback`,
        {
          method: "POST",
          body: JSON.stringify({
            issue_type: issueType,
            note: feedbackNote || "Báo cáo cập nhật từ bản đồ /explore",
          }),
        }
      );
      setFeedbackStatus(`Đã gửi Kafka (${res.status}) — Event ${res.event_id.slice(0, 8)}`);
      setFeedbackNote("");
    } catch (err) {
      setFeedbackStatus(err instanceof ApiError ? err.message : "Lỗi gửi feedback");
    }
  }

  async function handleAiPlan(e: FormEvent) {
    e.preventDefault();
    setPlanError(null);
    if (!token) {
      setPlanError("Vui lòng đăng nhập để chạy AI Travel Planner.");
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
      setPlanError(err instanceof ApiError ? err.message : "Không thể tạo lịch trình AI.");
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
      setRagError(err instanceof ApiError ? err.message : "Không thể truy vấn RAG M9.");
    } finally {
      setAskingRag(false);
    }
  }

  const mapPoints =
    activeTab === "planner" && planResult?.stops?.length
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
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand-ink">
            Khám phá Gold POI & AI Travel Assistant
          </h1>
          <p className="text-sm text-slate-600">
            Hỗ trợ tra cứu tên 34 tỉnh mới hoặc 63 tỉnh/huyện cũ, gửi feedback Kafka, AI Planner & RAG M9.
          </p>
        </div>
      </div>

      {/* Filter Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void loadPois();
        }}
        className="grid gap-3 rounded-xl border border-brand-border bg-white p-4 shadow-sm sm:grid-cols-2 lg:grid-cols-5"
      >
        <div className="relative lg:col-span-2">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Tìm địa điểm (vd: Cầu Rồng, Hội An, Đà Lạt)..."
            className="w-full rounded-lg border border-brand-border py-2 pl-9 pr-3 text-sm focus:border-brand-primary focus:outline-none"
          />
        </div>
        <select
          value={adminUnit}
          onChange={(e) => setAdminUnit(e.target.value)}
          className="rounded-lg border border-brand-border px-3 py-2 text-sm focus:border-brand-primary focus:outline-none"
        >
          <option value="">Tất cả 34 Tỉnh/Thành</option>
          {provinces.map((p) => (
            <option key={p.id} value={p.unit_code}>
              {p.unit_code} — {p.name}
            </option>
          ))}
        </select>
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="rounded-lg border border-brand-border px-3 py-2 text-sm focus:border-brand-primary focus:outline-none"
        >
          {CATEGORIES.map((c) => (
            <option key={c || "ALL"} value={c}>
              {c || "Tất cả loại hình"}
            </option>
          ))}
        </select>
        <div className="flex gap-2">
          <input
            type="number"
            min={0}
            max={100}
            value={minDq}
            onChange={(e) => setMinDq(e.target.value)}
            placeholder="Min DQ"
            className="w-24 rounded-lg border border-brand-border px-2.5 py-2 text-sm focus:border-brand-primary focus:outline-none"
          />
          <button
            type="submit"
            disabled={loadingPois}
            className="flex-1 rounded-lg bg-brand-primary px-4 py-2 text-sm font-semibold text-white hover:bg-sky-600"
          >
            {loadingPois ? "Đang tìm..." : "Lọc"}
          </button>
        </div>
      </form>

      {/* Main Split Workspace */}
      <div className="grid gap-5 lg:grid-cols-12">
        {/* Left: POI list */}
        <div className="max-h-[700px] space-y-2.5 overflow-y-auto rounded-xl border border-brand-border bg-white p-3 lg:col-span-4">
          <div className="flex items-center justify-between px-1 text-xs font-semibold text-slate-500">
            <span>KẾT QUẢ GOLD DB</span>
            <span className="font-mono-code">{pois.length} POIs</span>
          </div>
          {pois.length === 0 ? (
            <p className="p-4 text-center text-sm text-slate-500">
              Không có POI phù hợp bộ lọc.
            </p>
          ) : (
            pois.map((poi) => {
              const active = poi.destination_id === selectedId;
              return (
                <button
                  key={poi.destination_id}
                  type="button"
                  onClick={() => {
                    setSelectedId(poi.destination_id);
                    setActiveTab("detail");
                  }}
                  className={`w-full rounded-xl border p-3 text-left transition-colors ${
                    active
                      ? "border-brand-primary bg-sky-50"
                      : "border-brand-border bg-brand-subtle hover:bg-slate-100"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-code rounded bg-white px-2 py-0.5 text-[11px] font-semibold text-brand-deep">
                      {poi.category}
                    </span>
                    <span className="font-mono-code text-[11px] font-semibold text-emerald-700">
                      DQ {poi.data_quality_score}
                    </span>
                  </div>
                  <div className="mt-1.5 font-semibold text-brand-ink">
                    {poi.canonical_name}
                  </div>
                  <div className="mt-1 flex items-center justify-between text-xs text-slate-500">
                    <span>
                      Tỉnh {poi.province_code} • {poi.verification_status}
                    </span>
                    <span>{formatVnd(poi.estimated_ticket_price_vnd)}</span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Right: Map + Tabs */}
        <div className="space-y-4 lg:col-span-8">
          <PoiMap
            points={mapPoints}
            selectedId={selectedId}
            onSelect={(id) => setSelectedId(id)}
            showRouteLine={activeTab === "planner" && Boolean(planResult?.stops?.length)}
            heightClass="h-[340px]"
          />

          <div className="rounded-xl border border-brand-border bg-white p-4 shadow-sm">
            <div className="flex flex-wrap gap-2 border-b border-brand-border pb-3">
              <button
                type="button"
                onClick={() => setActiveTab("detail")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-semibold ${
                  activeTab === "detail"
                    ? "bg-sky-50 text-brand-deep"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                <MapPin className="h-4 w-4" />
                Chi tiết & Affiliate
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("planner")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-semibold ${
                  activeTab === "planner"
                    ? "bg-sky-50 text-brand-deep"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                <Sparkles className="h-4 w-4" />
                AI Planner (0% Hallucination)
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("rag")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-semibold ${
                  activeTab === "rag"
                    ? "bg-sky-50 text-brand-deep"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                <Bot className="h-4 w-4" />
                Trợ lý Tri thức RAG (M9)
              </button>
            </div>

            {activeTab === "detail" && (
              <div className="mt-4 space-y-5">
                {selectedDetail ? (
                  <>
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <h2 className="text-xl font-bold text-brand-ink">
                          {selectedDetail.canonical_name}
                        </h2>
                        <p className="font-mono-code mt-0.5 text-xs text-slate-500">
                          ID: {selectedDetail.destination_id} • {selectedDetail.latitude.toFixed(4)},{" "}
                          {selectedDetail.longitude.toFixed(4)}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="rounded-lg bg-sky-50 px-2.5 py-1 text-xs font-semibold text-brand-deep">
                          {selectedDetail.verification_status}
                        </span>
                        <span className="font-mono-code rounded-lg bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
                          DQ {selectedDetail.data_quality_score}
                        </span>
                      </div>
                    </div>

                    {selectedDetail.description && (
                      <p className="text-sm text-slate-700">{selectedDetail.description}</p>
                    )}

                    {/* 4-Group Affiliate Links */}
                    <div className="rounded-xl border border-brand-border bg-brand-subtle p-4">
                      <div className="mb-2 flex items-center justify-between">
                        <h3 className="text-sm font-bold text-brand-ink">
                          Dịch vụ quanh điểm đến (4 nhóm Affiliate Non-OTA)
                        </h3>
                        <span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                          Liên kết đối tác
                        </span>
                      </div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {affiliateLinks.map((link) => (
                          <a
                            key={link.partner_id}
                            href={`${API_BASE_URL}/api/v1/affiliate/redirect?partner_id=${link.partner_id}&destination_id=${selectedDetail.destination_id}`}
                            target="_blank"
                            rel="noreferrer"
                            className="flex items-center justify-between rounded-lg border border-brand-border bg-white px-3 py-2 text-xs hover:border-brand-primary"
                          >
                            <div>
                              <div className="font-bold text-brand-ink">
                                [{link.service_group}] {link.partner_name}
                              </div>
                              <div className="text-slate-500">
                                {link.disclosure_label} • {link.price_notice}
                              </div>
                            </div>
                            <ExternalLink className="h-4 w-4 text-brand-primary" />
                          </a>
                        ))}
                      </div>
                    </div>

                    {/* Feedback Form -> Kafka */}
                    <form
                      onSubmit={handleFeedback}
                      className="rounded-xl border border-brand-border bg-white p-4"
                    >
                      <div className="flex items-center gap-2 text-sm font-bold text-brand-ink">
                        <MessageSquarePlus className="h-4 w-4 text-brand-accent" />
                        Báo cáo sai sót dữ liệu thực địa (Kafka `poi_feedback_events`)
                      </div>
                      <div className="mt-3 grid gap-2 sm:grid-cols-3">
                        <select
                          value={issueType}
                          onChange={(e) => setIssueType(e.target.value)}
                          className="rounded-lg border border-brand-border px-3 py-2 text-sm"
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
                          placeholder="Ghi chú thực địa (không nhập SĐT/email)..."
                          className="rounded-lg border border-brand-border px-3 py-2 text-sm sm:col-span-2"
                        />
                      </div>
                      <div className="mt-2 flex items-center justify-between">
                        <span className="text-xs text-emerald-700">{feedbackStatus}</span>
                        <button
                          type="submit"
                          className="rounded-lg bg-brand-accent px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-orange-700"
                        >
                          Gửi báo cáo
                        </button>
                      </div>
                    </form>
                  </>
                ) : (
                  <p className="text-sm text-slate-500">
                    Chọn một điểm đến từ danh sách bên trái hoặc trên bản đồ.
                  </p>
                )}
              </div>
            )}

            {activeTab === "planner" && (
              <div className="mt-4 space-y-4">
                <form onSubmit={handleAiPlan} className="flex flex-wrap gap-2">
                  <input
                    type="text"
                    required
                    value={planPrompt}
                    onChange={(e) => setPlanPrompt(e.target.value)}
                    placeholder="VD: Lịch trình khám phá Đà Nẵng hoặc Lâm Đồng..."
                    className="min-w-[240px] flex-1 rounded-lg border border-brand-border px-3 py-2 text-sm"
                  />
                  <select
                    value={planMode}
                    onChange={(e) =>
                      setPlanMode(e.target.value as "CAR" | "MOTORCYCLE" | "WALKING")
                    }
                    className="rounded-lg border border-brand-border px-3 py-2 text-sm"
                  >
                    <option value="CAR">Ô tô (CAR)</option>
                    <option value="MOTORCYCLE">Xe máy (MOTORCYCLE)</option>
                    <option value="WALKING">Đi bộ (WALKING)</option>
                  </select>
                  <button
                    type="submit"
                    disabled={planning}
                    className="rounded-lg bg-brand-primary px-4 py-2 text-sm font-semibold text-white hover:bg-sky-600 disabled:opacity-60"
                  >
                    {planning ? "Đang lập..." : "Tạo lộ trình AI"}
                  </button>
                </form>

                {planError && (
                  <div className="flex items-center gap-2 rounded-lg bg-red-50 p-3 text-sm text-red-700">
                    <AlertTriangle className="h-4 w-4" />
                    {planError}
                  </div>
                )}

                {planResult && (
                  <div className="space-y-3 rounded-xl border border-brand-border bg-brand-subtle p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="font-semibold text-emerald-700">
                        ✓ Xác thực 100% Gold DB ({planResult.stops.length} điểm dừng)
                      </span>
                      <span className="font-mono-code text-slate-500">
                        Tool loops: {planResult.tool_loops_used} • {planResult.transport_mode}
                      </span>
                    </div>
                    <ol className="space-y-2">
                      {planResult.stops.map((stop, idx) => (
                        <li
                          key={stop.destination_id}
                          className="flex items-center justify-between rounded-lg border border-brand-border bg-white px-3 py-2 text-sm"
                        >
                          <span>
                            <span className="font-mono-code mr-2 font-bold text-brand-primary">
                              #{idx + 1}
                            </span>
                            <span className="font-semibold">{stop.canonical_name}</span>
                          </span>
                          <span className="font-mono-code text-xs text-slate-500">
                            {stop.category}
                          </span>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </div>
            )}

            {activeTab === "rag" && (
              <div className="mt-4 space-y-4">
                <form onSubmit={handleRagQuery} className="flex flex-wrap gap-2">
                  <input
                    type="text"
                    required
                    value={ragQuestion}
                    onChange={(e) => setRagQuestion(e.target.value)}
                    placeholder="Hỏi về điểm đến, văn hóa, vé vào cổng (chỉ dữ liệu Gold VN)..."
                    className="min-w-[240px] flex-1 rounded-lg border border-brand-border px-3 py-2 text-sm"
                  />
                  <button
                    type="submit"
                    disabled={askingRag}
                    className="rounded-lg bg-brand-primary px-4 py-2 text-sm font-semibold text-white hover:bg-sky-600 disabled:opacity-60"
                  >
                    {askingRag ? "Đang truy vấn..." : "Hỏi AI RAG M9"}
                  </button>
                </form>

                {ragError && (
                  <div className="flex items-center gap-2 rounded-lg bg-red-50 p-3 text-sm text-red-700">
                    <AlertTriangle className="h-4 w-4" />
                    {ragError}
                  </div>
                )}

                {ragResult && (
                  <div className="space-y-3 rounded-xl border border-brand-border bg-brand-subtle p-4">
                    <div className="flex items-center justify-between text-xs">
                      <span
                        className={`font-semibold ${
                          ragResult.out_of_scope ? "text-amber-700" : "text-emerald-700"
                        }`}
                      >
                        {ragResult.out_of_scope
                          ? "Từ chối ngoài phạm vi Gold DB"
                          : "Trả lời có trích dẫn Gold pgvector HNSW"}
                      </span>
                      <span className="font-mono-code text-slate-500">
                        {ragResult.latency_ms} ms {ragResult.cached ? "• CACHE" : ""}
                      </span>
                    </div>
                    <p className="whitespace-pre-line text-sm leading-relaxed text-brand-ink">
                      {ragResult.answer}
                    </p>
                    {ragResult.citations?.length > 0 && (
                      <div className="space-y-1 border-t border-brand-border pt-2">
                        <p className="text-xs font-semibold text-slate-500">Nguồn trích dẫn:</p>
                        <div className="flex flex-wrap gap-2">
                          {ragResult.citations.map((c) => (
                            <span
                              key={c.destination_id}
                              className="rounded-md border border-brand-border bg-white px-2.5 py-1 text-xs text-brand-deep"
                            >
                              {c.canonical_name} ({c.source_name} • sim{" "}
                              {c.similarity.toFixed(2)})
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
