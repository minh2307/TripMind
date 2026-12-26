"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import {
  AdminUnitItem,
  ApiError,
  apiFetch,
  DestinationItem,
  formatVnd,
  getStoredToken,
} from "@/lib/api";

type FilterTab = "all" | "itinerary" | "places" | "weather";

interface KnowledgeCitation {
  destination_id: string;
  canonical_name: string;
  province_code?: string;
  source_name?: string;
  similarity?: number;
  verification_status?: string;
}

interface KnowledgeQueryResponse {
  answer: string;
  grounded: boolean;
  refused_out_of_scope?: boolean;
  out_of_scope?: boolean;
  citations: KnowledgeCitation[];
  latency_ms?: number;
  cached?: boolean;
}

interface ConversationTurn {
  id: string;
  question: string;
  answer: string;
  latencyLabel: string;
  citations: KnowledgeCitation[];
  destinations: DestinationItem[];
  requiresLoginHint: boolean;
  errorText?: string;
  vote?: "up" | "down" | null;
  copied?: boolean;
}

const QUICK_CHIPS = [
  { icon: "restaurant", label: "3 ngày ở Đà Nẵng ăn gì?" },
  { icon: "hotel", label: "Tìm khách sạn gần biển" },
  { icon: "umbrella", label: "Mưa ở Hội An đi đâu (Plan B)?" },
  { icon: "person_pin_circle", label: "Thuê hướng dẫn viên bản địa" },
];

const FOLLOWUP_CHIPS = [
  "Chi tiết chi phí ăn ở từng ngày?",
  "Đổi lịch trình cho gia đình có trẻ nhỏ",
  "Gợi ý thêm 3 quán hải sản bình dân",
];

const FILTER_TABS: { id: FilterTab; label: string }[] = [
  { id: "all", label: "Tất cả trả lời" },
  { id: "itinerary", label: "Lịch trình đề xuất" },
  { id: "places", label: "Địa điểm & Ẩm thực" },
  { id: "weather", label: "Dự phòng thời tiết" },
];

const CATEGORY_LABELS: Record<string, string> = {
  BEACH: "Biển",
  MOUNTAIN: "Núi",
  CULTURE: "Văn hóa",
  FOOD: "Ẩm thực",
  ENTERTAINMENT: "Giải trí",
};

const SHOWCASE_COPY_TEXT =
  "Lịch trình 3 ngày 2 đêm Đà Nẵng – Hội An (5,5 – 7 triệu VND/người): Ngày 1 Bán đảo Sơn Trà & Chợ Cồn; Ngày 2 Phố cổ Hội An & sông Hoài; Ngày 3 Biển Mỹ Khê & cà phê đặc sản. Plan B: nếu mưa > 70% buổi chiều, đổi Biển Mỹ Khê sang Bảo tàng Điêu khắc Chăm & cà phê Hải Châu.";

export function AiTravelAssistant() {
  const [totalPois, setTotalPois] = useState<number | null>(null);
  const [provinces, setProvinces] = useState<AdminUnitItem[]>([]);
  const [selectedProvince, setSelectedProvince] = useState("");
  const [heroPrompt, setHeroPrompt] = useState("");
  const [followupPrompt, setFollowupPrompt] = useState("");
  const [activeFilter, setActiveFilter] = useState<FilterTab>("all");
  const [turns, setTurns] = useState<ConversationTurn[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [showcaseVote, setShowcaseVote] = useState<"up" | "down" | null>(null);
  const [showcaseCopied, setShowcaseCopied] = useState(false);

  useEffect(() => {
    apiFetch<{ items: DestinationItem[]; total: number }>("/api/v1/destinations?page_size=4")
      .then((res) => {
        if (typeof res.total === "number") setTotalPois(res.total);
      })
      .catch(() => {});

    apiFetch<{ items: AdminUnitItem[] }>("/api/v1/admin-units?level_type=PROVINCE")
      .then((res) => {
        if (Array.isArray(res.items)) setProvinces(res.items);
      })
      .catch(() => {});
  }, []);

  async function submitQuestion(rawQuestion: string) {
    const question = rawQuestion.trim();
    if (!question || submitting) return;

    setSubmitting(true);
    const turnId = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;

    const runPublicDestinationFallback = async (
      needsAuth: boolean
    ): Promise<ConversationTurn> => {
      try {
        const params = new URLSearchParams({
          search: question,
          page_size: "3",
        });
        if (selectedProvince) {
          params.set("province_code", selectedProvince);
        }
        const res = await apiFetch<{ items: DestinationItem[]; total: number }>(
          `/api/v1/destinations?${params.toString()}`
        );
        const items = res.items || [];
        return {
          id: turnId,
          question,
          answer:
            items.length > 0
              ? `Tìm thấy ${items.length} điểm đến phù hợp với "${question}" trong dữ liệu đã kiểm chứng:`
              : `Chưa tìm thấy điểm đến khớp trực tiếp với "${question}". Bạn thử mở rộng từ khóa hoặc xem toàn bộ trên bản đồ nhé.`,
          latencyLabel: "Dữ liệu trực tiếp",
          citations: [],
          destinations: items,
          requiresLoginHint: needsAuth,
          vote: null,
        };
      } catch {
        return {
          id: turnId,
          question,
          answer:
            "Hiện chưa thể kết nối tới dữ liệu điểm đến. Vui lòng thử lại sau ít phút.",
          latencyLabel: "Tạm gián đoạn",
          citations: [],
          destinations: [],
          requiresLoginHint: needsAuth,
          errorText: "Không thể tải dữ liệu phản hồi lúc này.",
          vote: null,
        };
      }
    };

    try {
      const token = getStoredToken();
      if (!token) {
        const fallbackTurn = await runPublicDestinationFallback(true);
        setTurns((prev) => [...prev, fallbackTurn]);
        return;
      }

      try {
        const res = await apiFetch<KnowledgeQueryResponse>("/api/v1/ai/knowledge-query", {
          method: "POST",
          body: JSON.stringify({
            question,
            province_code: selectedProvince || undefined,
            top_k: 4,
          }),
        });
        const latencyLabel =
          typeof res.latency_ms === "number"
            ? res.latency_ms >= 1000
              ? `${(res.latency_ms / 1000).toFixed(1)}s`
              : `${res.latency_ms}ms`
            : "Đã xác thực";

        setTurns((prev) => [
          ...prev,
          {
            id: turnId,
            question,
            answer: res.answer,
            latencyLabel,
            citations: Array.isArray(res.citations) ? res.citations : [],
            destinations: [],
            requiresLoginHint: false,
            vote: null,
          },
        ]);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          const fallbackTurn = await runPublicDestinationFallback(true);
          setTurns((prev) => [...prev, fallbackTurn]);
        } else {
          const message =
            err instanceof ApiError
              ? err.message
              : "Chưa thể xử lý câu hỏi lúc này. Vui lòng thử lại.";
          setTurns((prev) => [
            ...prev,
            {
              id: turnId,
              question,
              answer: message,
              latencyLabel: "Thông báo",
              citations: [],
              destinations: [],
              requiresLoginHint: false,
              errorText: message,
              vote: null,
            },
          ]);
        }
      }
    } finally {
      setSubmitting(false);
    }
  }

  function handleHeroSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!heroPrompt.trim()) return;
    const text = heroPrompt;
    setHeroPrompt("");
    void submitQuestion(text);
  }

  function handleFollowupSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!followupPrompt.trim()) return;
    const text = followupPrompt;
    setFollowupPrompt("");
    void submitQuestion(text);
  }

  async function handleCopyShowcase() {
    try {
      await navigator.clipboard?.writeText(SHOWCASE_COPY_TEXT);
    } catch {
      // Clipboard API may be unavailable in restricted contexts.
    }
    setShowcaseCopied(true);
    setTimeout(() => setShowcaseCopied(false), 2000);
  }

  async function handleCopyTurn(turn: ConversationTurn) {
    try {
      await navigator.clipboard?.writeText(turn.answer);
    } catch {
      // Ignore clipboard failures in restricted contexts.
    }
    setTurns((prev) =>
      prev.map((t) => (t.id === turn.id ? { ...t, copied: true } : t))
    );
    setTimeout(() => {
      setTurns((prev) =>
        prev.map((t) => (t.id === turn.id ? { ...t, copied: false } : t))
      );
    }, 2000);
  }

  function handleNewConversation() {
    setTurns([]);
    setActiveFilter("all");
    setHeroPrompt("");
    setFollowupPrompt("");
  }

  const showItinerary = activeFilter === "all" || activeFilter === "itinerary";
  const showPlaces = activeFilter === "all" || activeFilter === "places";
  const showWeather = activeFilter === "all" || activeFilter === "weather";

  return (
    <div className="bg-[#F8FAFC] text-[#0F172A]">
      {/* 1. HERO HỎI ĐÁP AI */}
      <section className="relative w-full flex flex-col justify-between overflow-hidden -mt-[132px] pt-[132px] lg:-mt-[92px] lg:pt-[92px]">
        {/* Full-bleed Hero Background Image */}
        <img
          alt="Bờ biển Việt Nam nắng sớm trong xanh"
          className="absolute inset-0 w-full h-full object-cover object-center pointer-events-none select-none"
          src="/images/hero-coastal-vn.png"
        />
        {/* Soft Light Overlay & Smooth Gradient Fade into #F8FAFC */}
        <div className="absolute inset-0 bg-gradient-to-b from-white/80 via-white/55 to-[#F8FAFC] pointer-events-none" />
        <div className="absolute inset-x-0 bottom-0 h-32 bg-gradient-to-t from-[#F8FAFC] via-[#F8FAFC]/90 to-transparent pointer-events-none" />

        {/* Centered Hero AI Q&A Content */}
        <div className="relative z-10 max-w-4xl mx-auto px-4 md:px-8 pt-8 pb-10 md:pt-10 md:pb-12 text-center flex flex-col items-center">
          <div className="relative flex flex-col items-center">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute -inset-x-12 -inset-y-6 -z-10"
              style={{
                background:
                  "radial-gradient(ellipse at center, rgba(255,255,255,0.75) 0%, rgba(255,255,255,0.45) 45%, rgba(255,255,255,0) 75%)",
              }}
            />
            <h1 className="text-3xl sm:text-4xl md:text-5xl font-extrabold tracking-tight leading-[1.14] text-[#0F172A]">
              <span className="block">Hỏi đáp du lịch cùng AI.</span>
              <span className="block text-[#006591]">Chuẩn xác từng điểm đến.</span>
            </h1>
            <p className="mt-3 text-sm md:text-base text-[#0F172A]/90 max-w-2xl leading-relaxed font-medium">
              Đặt câu hỏi về điểm đến, ẩm thực, chi phí hay phương án dự phòng thời tiết — TripMind AI trả lời dựa trên dữ liệu đã kiểm chứng.
            </p>
          </div>

          {/* Centered AI Prompt Input with Subtle Gradient Glow */}
          <form
            noValidate
            onSubmit={handleHeroSubmit}
            className="mt-6 w-full max-w-2xl p-[2px] rounded-full bg-gradient-to-r from-[#006591] via-[#0EA5E9] to-[#7BD0FF] shadow-xl"
          >
            <div className="bg-white rounded-full px-2.5 py-2 flex items-center gap-2 sm:gap-3">
              <div className="w-9 h-9 sm:w-10 sm:h-10 rounded-full flex items-center justify-center shrink-0 bg-[#E0F2FE] text-[#006591]">
                <svg
                  fill="none"
                  height="19"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  viewBox="0 0 24 24"
                  width="19"
                >
                  <circle cx="12" cy="12" r="10" />
                  <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
                </svg>
              </div>
              <select
                aria-label="Chọn tỉnh thành"
                value={selectedProvince}
                onChange={(e) => setSelectedProvince(e.target.value)}
                className="hidden sm:inline-flex items-center px-3 py-1.5 rounded-full bg-[#F8FAFC] border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] hover:bg-[#F1F5F9] transition-colors shrink-0 max-w-[140px] focus:outline-none"
              >
                <option value="">Toàn quốc</option>
                {provinces.map((p) => (
                  <option key={p.id} value={p.unit_code}>
                    {p.name}
                  </option>
                ))}
              </select>
              <input
                type="text"
                value={heroPrompt}
                onChange={(e) => setHeroPrompt(e.target.value)}
                placeholder="Hỏi TripMind: 3 ngày ở Đà Nẵng ăn gì, đi đâu?"
                aria-label="Đặt câu hỏi du lịch cho TripMind AI"
                className="flex-1 bg-transparent border-0 text-sm md:text-base text-[#0F172A] placeholder:text-[#0F172A]/50 focus:outline-none focus:ring-0 px-1 min-w-0"
              />
              <button
                type="submit"
                disabled={submitting}
                aria-label="Gửi yêu cầu"
                className="w-9 h-9 sm:w-10 sm:h-10 rounded-full text-white flex items-center justify-center shrink-0 shadow-sm transition-colors bg-[#0EA5E9] hover:bg-[#006591] disabled:opacity-60"
              >
                <svg
                  fill="none"
                  height="18"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2.4"
                  viewBox="0 0 24 24"
                  width="18"
                >
                  <path d="M12 19V5" />
                  <path d="m5 12 7-7 7 7" />
                </svg>
              </button>
            </div>
          </form>

          {/* 4 Quick-Action Chips */}
          <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
            {QUICK_CHIPS.map((chip) => (
              <button
                key={chip.label}
                type="button"
                disabled={submitting}
                onClick={() => void submitQuestion(chip.label)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-white/95 hover:bg-white text-xs font-semibold text-[#0F172A] shadow-sm border border-[#E2E8F0] transition-all"
              >
                <span className="material-symbols-outlined text-[15px] text-[#0EA5E9]">
                  {chip.icon}
                </span>
                <span>{chip.label}</span>
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* 2. KHU VỰC HỎI ĐÁP & HIỂN THỊ CÂU TRẢ LỜI AI TRỰC TIẾP */}
      <section className="bg-[#F8FAFC] pt-2 pb-12 px-4 md:px-8">
        <div className="max-w-5xl mx-auto">
          {/* Thanh điều khiển phiên hỏi đáp gọn */}
          <div className="flex flex-wrap items-center justify-between gap-3 pb-5 border-b border-[#E2E8F0]">
            <div className="flex flex-wrap items-center gap-2">
              {FILTER_TABS.map((tab) => {
                const isActive = activeFilter === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    aria-pressed={isActive}
                    onClick={() => setActiveFilter(tab.id)}
                    className={
                      isActive
                        ? "px-3.5 py-1.5 rounded-full bg-[#0F172A] text-white text-xs font-semibold transition-colors"
                        : "px-3.5 py-1.5 rounded-full bg-white border border-[#E2E8F0] text-[#0F172A]/80 hover:text-[#0F172A] text-xs font-semibold transition-colors"
                    }
                  >
                    {tab.label}
                  </button>
                );
              })}
              <span className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#E0F2FE] text-[#0369A1] text-[11px] font-bold">
                <span className="w-1.5 h-1.5 rounded-full bg-[#0EA5E9]" />
                {totalPois !== null
                  ? `Dữ liệu 34 tỉnh · ${totalPois.toLocaleString("vi-VN")} địa điểm`
                  : "Dữ liệu 34 tỉnh xác thực"}
              </span>
            </div>
            <button
              type="button"
              onClick={handleNewConversation}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-white border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] hover:bg-[#F1F5F9] transition-colors"
            >
              <span>Cuộc trò chuyện mới</span>
              <span className="text-sm leading-none">+</span>
            </button>
          </div>

          {/* Luồng hội thoại */}
          <div className="mt-6 space-y-6">
            {/* Tin nhắn người dùng mẫu (căn phải) */}
            <div className="flex justify-end">
              <div className="max-w-2xl bg-[#0F172A] text-white rounded-2xl rounded-tr-sm px-5 py-3.5 shadow-sm">
                <p className="text-sm md:text-[15px] leading-relaxed font-medium">
                  3 ngày ở Đà Nẵng – Hội An ăn gì, đi đâu cho 2 người, ngân sách vừa phải và có phương án dự phòng nếu trời mưa?
                </p>
              </div>
            </div>

            {/* Khối trả lời của TripMind AI (căn trái) */}
            <div className="bg-white rounded-[28px] border border-[#E2E8F0] shadow-sm p-6 md:p-8 space-y-6">
              {/* Header thẻ trả lời */}
              <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#E2E8F0]">
                <div className="flex flex-wrap items-center gap-2.5">
                  <div className="w-8 h-8 rounded-full bg-[#006591] text-white flex items-center justify-center shrink-0">
                    <svg
                      fill="none"
                      height="16"
                      stroke="currentColor"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth="2"
                      viewBox="0 0 24 24"
                      width="16"
                    >
                      <circle cx="12" cy="12" r="10" />
                      <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
                    </svg>
                  </div>
                  <span className="text-sm font-extrabold text-[#0F172A]">TripMind AI</span>
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#E0F2FE] text-[#0369A1] text-[11px] font-bold">
                    <span className="material-symbols-outlined text-[13px]">verified</span>
                    Đã kiểm chứng từ 12 điểm đến &amp; dự báo thời tiết
                  </span>
                </div>
                <span className="text-xs font-semibold text-[#0F172A]/50">1.2s</span>
              </div>

              {/* Phần trả lời văn bản tự nhiên */}
              <div className="text-sm md:text-[15px] text-[#0F172A]/90 leading-relaxed space-y-3">
                <p>
                  Với lịch trình <strong>3 ngày 2 đêm Đà Nẵng – Hội An</strong> cho 2 người theo ngân sách vừa phải (ước tính khoảng <strong>5,5 – 7 triệu VND/người</strong> đã gồm lưu trú, ăn uống và di chuyển), bạn nên kết hợp tham quan biển – bán đảo vào buổi sáng và khám phá phố cổ, ẩm thực địa phương về chiều tối.
                </p>
                <p>
                  Buổi trưa ngày 1 ghé{" "}
                  <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-[#E0F2FE] text-[#0369A1] text-xs font-bold">
                    [1] Chợ Cồn
                  </span>{" "}
                  để thưởng thức bánh bèo, mì Quảng và chè xoa xoa; nếu chiều ngày 3 gặp mưa, tuyến sẽ tự động chuyển sang không gian trong nhà tại{" "}
                  <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-[#E0F2FE] text-[#0369A1] text-xs font-bold">
                    [2] Bảo tàng Chăm
                  </span>{" "}
                  trước khi di chuyển qua{" "}
                  <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-[#E0F2FE] text-[#0369A1] text-xs font-bold">
                    [3] Phố cổ Hội An
                  </span>
                  .
                </p>
              </div>

              {/* 3 thẻ tóm tắt theo ngày */}
              {showItinerary && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4" data-testid="showcase-itinerary">
                  <div className="bg-[#F8FAFC] rounded-2xl p-4 border border-[#E2E8F0] space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="px-2.5 py-0.5 rounded-full bg-[#006591] text-white text-[11px] font-bold">
                        Ngày 1
                      </span>
                      <span className="text-xs font-bold text-[#0F172A]/70">~1,4 triệu/người</span>
                    </div>
                    <h4 className="text-sm font-extrabold text-[#0F172A]">
                      Bán đảo Sơn Trà &amp; Chợ Cồn
                    </h4>
                    <p className="text-xs text-[#0F172A]/75 leading-relaxed">
                      08:00 Chùa Linh Ứng · 12:00 Ẩm thực Chợ Cồn · 19:30 Cầu Rồng &amp; chợ đêm Sơn Trà.
                    </p>
                  </div>
                  <div className="bg-[#F8FAFC] rounded-2xl p-4 border border-[#E2E8F0] space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="px-2.5 py-0.5 rounded-full bg-[#006591] text-white text-[11px] font-bold">
                        Ngày 2
                      </span>
                      <span className="text-xs font-bold text-[#0F172A]/70">~1,6 triệu/người</span>
                    </div>
                    <h4 className="text-sm font-extrabold text-[#0F172A]">
                      Phố cổ Hội An &amp; sông Hoài
                    </h4>
                    <p className="text-xs text-[#0F172A]/75 leading-relaxed">
                      09:00 Làng gốm Thanh Hà · 15:30 Dạo Phố cổ &amp; Chùa Cầu · 18:30 Cao lầu &amp; thả hoa đăng.
                    </p>
                  </div>
                  <div className="bg-[#F8FAFC] rounded-2xl p-4 border border-[#E2E8F0] space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="px-2.5 py-0.5 rounded-full bg-[#006591] text-white text-[11px] font-bold">
                        Ngày 3
                      </span>
                      <span className="text-xs font-bold text-[#0F172A]/70">~1,1 triệu/người</span>
                    </div>
                    <h4 className="text-sm font-extrabold text-[#0F172A]">
                      Biển Mỹ Khê &amp; cà phê đặc sản
                    </h4>
                    <p className="text-xs text-[#0F172A]/75 leading-relaxed">
                      07:00 Tắm biển Mỹ Khê · 10:30 Cà phê muối Hải Châu · 14:00 Mua đặc sản &amp; ra sân bay.
                    </p>
                  </div>
                </div>
              )}

              {/* Hộp cảnh báo AI Plan B (Dự phòng thời tiết) */}
              {showWeather && (
                <div
                  className="rounded-2xl bg-[#FFFBEB] border border-[#FDE68A] p-4 flex items-start gap-3"
                  data-testid="showcase-weather"
                >
                  <div className="w-8 h-8 rounded-full bg-[#FEF3C7] text-[#D97706] flex items-center justify-center shrink-0 mt-0.5">
                    <span className="material-symbols-outlined text-[18px]">thunderstorm</span>
                  </div>
                  <div>
                    <div className="text-xs font-extrabold uppercase tracking-wide text-[#B45309]">
                      AI Plan B · Dự phòng thời tiết
                    </div>
                    <p className="mt-1 text-xs sm:text-sm font-medium text-[#0F172A] leading-relaxed">
                      Nếu mưa &gt; 70% buổi chiều: Tự động đổi Bãi biển Mỹ Khê → Bảo tàng Điêu khắc Chăm &amp; không gian cà phê trong nhà tại Hải Châu.
                    </p>
                  </div>
                </div>
              )}

              {/* Hàng 3 thẻ địa điểm/ẩm thực gợi ý nhỏ */}
              {showPlaces && (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4" data-testid="showcase-places">
                  <div className="rounded-2xl border border-[#E2E8F0] bg-white overflow-hidden flex flex-col">
                    <div className="relative h-32 bg-[#F1F5F9]">
                      <img
                        alt="Cầu Rồng & Đà Nẵng"
                        className="w-full h-full object-cover"
                        src="/images/danang-dragon-bridge.jpg"
                      />
                      <span className="absolute top-2.5 left-2.5 px-2.5 py-0.5 rounded-full bg-white/95 text-[10px] font-bold text-[#0F172A]">
                        Tham quan
                      </span>
                    </div>
                    <div className="p-3.5 flex-1 flex flex-col justify-between gap-2">
                      <div>
                        <h5 className="text-sm font-bold text-[#0F172A]">Cầu Rồng &amp; Bờ sông Hàn</h5>
                        <p className="text-xs text-[#0F172A]/65 mt-0.5">
                          Miễn phí · Phun lửa cuối tuần
                        </p>
                      </div>
                      <Link
                        href="/trips"
                        className="w-full py-1.5 rounded-full bg-[#F8FAFC] hover:bg-[#0EA5E9] hover:text-white border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] transition-colors text-center block"
                      >
                        + Thêm vào chuyến đi
                      </Link>
                    </div>
                  </div>

                  <div className="rounded-2xl border border-[#E2E8F0] bg-white overflow-hidden flex flex-col">
                    <div className="relative h-32 bg-[#F1F5F9]">
                      <img
                        alt="Phố cổ Hội An"
                        className="w-full h-full object-cover"
                        src="/images/hoian-ancient-town.jpg"
                      />
                      <span className="absolute top-2.5 left-2.5 px-2.5 py-0.5 rounded-full bg-white/95 text-[10px] font-bold text-[#0F172A]">
                        Ẩm thực
                      </span>
                    </div>
                    <div className="p-3.5 flex-1 flex flex-col justify-between gap-2">
                      <div>
                        <h5 className="text-sm font-bold text-[#0F172A]">Phố cổ Hội An &amp; Cao lầu</h5>
                        <p className="text-xs text-[#0F172A]/65 mt-0.5">
                          45.000 – 120.000đ/món
                        </p>
                      </div>
                      <Link
                        href="/trips"
                        className="w-full py-1.5 rounded-full bg-[#F8FAFC] hover:bg-[#0EA5E9] hover:text-white border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] transition-colors text-center block"
                      >
                        + Thêm vào chuyến đi
                      </Link>
                    </div>
                  </div>

                  <div className="rounded-2xl border border-[#E2E8F0] bg-white overflow-hidden flex flex-col">
                    <div className="relative h-32 bg-[#F1F5F9]">
                      <img
                        alt="Biển Mỹ Khê"
                        className="w-full h-full object-cover"
                        src="/images/mykhe-beach-hotel.jpg"
                      />
                      <span className="absolute top-2.5 left-2.5 px-2.5 py-0.5 rounded-full bg-white/95 text-[10px] font-bold text-[#0F172A]">
                        Lưu trú
                      </span>
                    </div>
                    <div className="p-3.5 flex-1 flex flex-col justify-between gap-2">
                      <div>
                        <h5 className="text-sm font-bold text-[#0F172A]">Khách sạn ven biển Mỹ Khê</h5>
                        <p className="text-xs text-[#0F172A]/65 mt-0.5">
                          850.000 – 1.400.000đ/đêm
                        </p>
                      </div>
                      <Link
                        href="/trips"
                        className="w-full py-1.5 rounded-full bg-[#F8FAFC] hover:bg-[#0EA5E9] hover:text-white border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] transition-colors text-center block"
                      >
                        + Thêm vào chuyến đi
                      </Link>
                    </div>
                  </div>
                </div>
              )}

              {/* Nguồn trích dẫn & Gợi ý Thổ địa */}
              <div className="pt-2 flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-t border-[#E2E8F0]">
                <span className="text-xs font-medium text-[#0F172A]/60">
                  Nguồn: Dữ liệu điểm đến Đà Nẵng · Hội An
                </span>
                <div className="flex items-center justify-between sm:justify-end gap-3 bg-[#F8FAFC] rounded-full pl-2 pr-1.5 py-1 border border-[#E2E8F0]">
                  <div className="flex items-center gap-2">
                    <span className="w-6 h-6 rounded-full bg-[#0F172A] text-white text-[10px] font-bold flex items-center justify-center">
                      LL
                    </span>
                    <span className="text-xs font-semibold text-[#0F172A]">
                      @linh.local · Thổ địa Hội An · Phản hồi trong 15p
                    </span>
                  </div>
                  <Link
                    href="/explore"
                    className="px-3 py-1 rounded-full bg-white border border-[#E2E8F0] text-xs font-bold text-[#0F172A] hover:bg-[#0EA5E9] hover:text-white hover:border-[#0EA5E9] transition-colors shrink-0"
                  >
                    Hỏi thổ địa
                  </Link>
                </div>
              </div>

              {/* Thanh hành động đáy câu trả lời */}
              <div className="pt-3 flex flex-wrap items-center justify-between gap-3 border-t border-[#E2E8F0]">
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    href="/trips"
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#0EA5E9] hover:bg-[#006591] text-white text-xs font-semibold shadow-sm transition-colors"
                  >
                    <span className="material-symbols-outlined text-[15px]">bookmark_add</span>
                    <span>Lưu thành lịch trình</span>
                  </Link>
                  <Link
                    href="/explore"
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-white hover:bg-[#F8FAFC] border border-[#E2E8F0] text-[#0F172A] text-xs font-semibold transition-colors"
                  >
                    <span className="material-symbols-outlined text-[15px]">map</span>
                    <span>Mở trên bản đồ</span>
                  </Link>
                  <button
                    type="button"
                    onClick={() => void handleCopyShowcase()}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-white hover:bg-[#F8FAFC] border border-[#E2E8F0] text-[#0F172A] text-xs font-semibold transition-colors"
                  >
                    <span className="material-symbols-outlined text-[15px]">content_copy</span>
                    <span>{showcaseCopied ? "Đã sao chép" : "Sao chép"}</span>
                  </button>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    aria-label="Hữu ích"
                    aria-pressed={showcaseVote === "up"}
                    onClick={() => setShowcaseVote((v) => (v === "up" ? null : "up"))}
                    className={`w-8 h-8 rounded-full border flex items-center justify-center text-sm transition-colors ${
                      showcaseVote === "up"
                        ? "bg-[#E0F2FE] border-[#0EA5E9]"
                        : "hover:bg-[#F8FAFC] border-[#E2E8F0]"
                    }`}
                  >
                    👍
                  </button>
                  <button
                    type="button"
                    aria-label="Chưa phù hợp"
                    aria-pressed={showcaseVote === "down"}
                    onClick={() => setShowcaseVote((v) => (v === "down" ? null : "down"))}
                    className={`w-8 h-8 rounded-full border flex items-center justify-center text-sm transition-colors ${
                      showcaseVote === "down"
                        ? "bg-[#FEE2E2] border-[#EF4444]"
                        : "hover:bg-[#F8FAFC] border-[#E2E8F0]"
                    }`}
                  >
                    👎
                  </button>
                </div>
              </div>
            </div>

            {/* Các lượt hỏi đáp trực tiếp người dùng vừa gửi */}
            {turns.map((turn) => (
              <div key={turn.id} className="space-y-4">
                <div className="flex justify-end">
                  <div className="max-w-2xl bg-[#0F172A] text-white rounded-2xl rounded-tr-sm px-5 py-3.5 shadow-sm">
                    <p className="text-sm md:text-[15px] leading-relaxed font-medium">
                      {turn.question}
                    </p>
                  </div>
                </div>

                <div className="bg-white rounded-[28px] border border-[#E2E8F0] shadow-sm p-6 md:p-8 space-y-5">
                  <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#E2E8F0]">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <div className="w-8 h-8 rounded-full bg-[#006591] text-white flex items-center justify-center shrink-0">
                        <svg
                          fill="none"
                          height="16"
                          stroke="currentColor"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          strokeWidth="2"
                          viewBox="0 0 24 24"
                          width="16"
                        >
                          <circle cx="12" cy="12" r="10" />
                          <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
                        </svg>
                      </div>
                      <span className="text-sm font-extrabold text-[#0F172A]">TripMind AI</span>
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#E0F2FE] text-[#0369A1] text-[11px] font-bold">
                        <span className="material-symbols-outlined text-[13px]">verified</span>
                        {turn.citations.length > 0
                          ? `Đối chiếu từ ${turn.citations.length} điểm đến`
                          : "Dữ liệu điểm đến Việt Nam"}
                      </span>
                    </div>
                    <span className="text-xs font-semibold text-[#0F172A]/50">
                      {turn.latencyLabel}
                    </span>
                  </div>

                  <p className="text-sm md:text-[15px] text-[#0F172A]/90 leading-relaxed whitespace-pre-line">
                    {turn.answer}
                  </p>

                  {turn.citations.length > 0 && (
                    <div className="flex flex-wrap items-center gap-2">
                      {turn.citations.map((cit, idx) => (
                        <Link
                          key={`${cit.destination_id}-${idx}`}
                          href={`/explore?q=${encodeURIComponent(cit.canonical_name)}`}
                          className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#E0F2FE] text-[#0369A1] text-xs font-bold hover:bg-[#BAE6FD] transition-colors"
                        >
                          <span>[{idx + 1}]</span>
                          <span>{cit.canonical_name}</span>
                        </Link>
                      ))}
                    </div>
                  )}

                  {turn.destinations.length > 0 && (
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                      {turn.destinations.map((dest) => (
                        <div
                          key={dest.destination_id}
                          className="rounded-2xl border border-[#E2E8F0] bg-[#F8FAFC] p-4 flex flex-col justify-between gap-3"
                        >
                          <div>
                            <span className="inline-block px-2.5 py-0.5 rounded-full bg-white border border-[#E2E8F0] text-[10px] font-bold text-[#006591]">
                              {CATEGORY_LABELS[dest.category] || "Điểm đến"}
                            </span>
                            <h5 className="text-sm font-bold text-[#0F172A] mt-2">
                              {dest.canonical_name}
                            </h5>
                            <p className="text-xs text-[#0F172A]/65 mt-1">
                              Giá tham khảo: {formatVnd(dest.estimated_ticket_price_vnd)}
                            </p>
                          </div>
                          <Link
                            href="/explore"
                            className="w-full py-1.5 rounded-full bg-white hover:bg-[#0EA5E9] hover:text-white border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] transition-colors text-center"
                          >
                            Xem trên bản đồ
                          </Link>
                        </div>
                      ))}
                    </div>
                  )}

                  {turn.requiresLoginHint && (
                    <div className="rounded-2xl bg-[#F0F9FF] border border-[#BAE6FD] p-3.5 flex flex-wrap items-center justify-between gap-3">
                      <span className="text-xs font-medium text-[#0369A1]">
                        Đăng nhập để nhận câu trả lời AI tổng hợp chuyên sâu và lưu tuyến đi cá nhân.
                      </span>
                      <Link
                        href="/login"
                        className="px-3.5 py-1.5 rounded-full bg-[#0EA5E9] hover:bg-[#006591] text-white text-xs font-semibold transition-colors"
                      >
                        Đăng nhập ngay
                      </Link>
                    </div>
                  )}

                  <div className="pt-3 flex flex-wrap items-center justify-between gap-3 border-t border-[#E2E8F0]">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        href="/trips"
                        className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#0EA5E9] hover:bg-[#006591] text-white text-xs font-semibold shadow-sm transition-colors"
                      >
                        <span className="material-symbols-outlined text-[15px]">bookmark_add</span>
                        <span>Lưu thành lịch trình</span>
                      </Link>
                      <Link
                        href="/explore"
                        className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-white hover:bg-[#F8FAFC] border border-[#E2E8F0] text-[#0F172A] text-xs font-semibold transition-colors"
                      >
                        <span className="material-symbols-outlined text-[15px]">map</span>
                        <span>Mở trên bản đồ</span>
                      </Link>
                      <button
                        type="button"
                        onClick={() => void handleCopyTurn(turn)}
                        className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-white hover:bg-[#F8FAFC] border border-[#E2E8F0] text-[#0F172A] text-xs font-semibold transition-colors"
                      >
                        <span className="material-symbols-outlined text-[15px]">content_copy</span>
                        <span>{turn.copied ? "Đã sao chép" : "Sao chép"}</span>
                      </button>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        aria-label="Hữu ích"
                        onClick={() =>
                          setTurns((prev) =>
                            prev.map((t) =>
                              t.id === turn.id
                                ? { ...t, vote: t.vote === "up" ? null : "up" }
                                : t
                            )
                          )
                        }
                        className={`w-8 h-8 rounded-full border flex items-center justify-center text-sm transition-colors ${
                          turn.vote === "up"
                            ? "bg-[#E0F2FE] border-[#0EA5E9]"
                            : "hover:bg-[#F8FAFC] border-[#E2E8F0]"
                        }`}
                      >
                        👍
                      </button>
                      <button
                        type="button"
                        aria-label="Chưa phù hợp"
                        onClick={() =>
                          setTurns((prev) =>
                            prev.map((t) =>
                              t.id === turn.id
                                ? { ...t, vote: t.vote === "down" ? null : "down" }
                                : t
                            )
                          )
                        }
                        className={`w-8 h-8 rounded-full border flex items-center justify-center text-sm transition-colors ${
                          turn.vote === "down"
                            ? "bg-[#FEE2E2] border-[#EF4444]"
                            : "hover:bg-[#F8FAFC] border-[#E2E8F0]"
                        }`}
                      >
                        👎
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            ))}

            {submitting && (
              <div className="bg-white rounded-[28px] border border-[#E2E8F0] shadow-sm p-6 text-sm text-[#0F172A]/70 flex items-center gap-3">
                <span className="w-2.5 h-2.5 rounded-full bg-[#0EA5E9] animate-pulse" />
                <span>TripMind AI đang đối chiếu dữ liệu điểm đến...</span>
              </div>
            )}
          </div>

          {/* Khu vực hỏi tiếp bên dưới câu trả lời */}
          <div className="mt-6 space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              {FOLLOWUP_CHIPS.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  disabled={submitting}
                  onClick={() => void submitQuestion(chip)}
                  className="px-3.5 py-1.5 rounded-full bg-white hover:bg-[#F1F5F9] border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] transition-colors"
                >
                  {chip}
                </button>
              ))}
            </div>
            <form
              noValidate
              onSubmit={handleFollowupSubmit}
              className="bg-white rounded-full px-3 py-2 flex items-center gap-3 shadow-sm border border-[#E2E8F0]"
            >
              <input
                type="text"
                value={followupPrompt}
                onChange={(e) => setFollowupPrompt(e.target.value)}
                placeholder="Hỏi tiếp TripMind để tinh chỉnh lịch trình hoặc tìm điểm ăn uống..."
                aria-label="Hỏi tiếp TripMind"
                className="flex-1 bg-transparent border-0 text-sm text-[#0F172A] placeholder:text-[#0F172A]/50 focus:outline-none focus:ring-0 px-2 min-w-0"
              />
              <button
                type="submit"
                disabled={submitting}
                aria-label="Gửi câu hỏi tiếp"
                className="w-9 h-9 rounded-full text-white flex items-center justify-center shrink-0 bg-[#0EA5E9] hover:bg-[#006591] transition-colors disabled:opacity-60"
              >
                <svg
                  fill="none"
                  height="16"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2.4"
                  viewBox="0 0 24 24"
                  width="16"
                >
                  <path d="M12 19V5" />
                  <path d="m5 12 7-7 7 7" />
                </svg>
              </button>
            </form>
          </div>
        </div>
      </section>
    </div>
  );
}
