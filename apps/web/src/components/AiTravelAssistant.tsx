"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import {
  AdminUnitItem,
  ApiError,
  apiFetch,
  DestinationItem,
  formatTicketPrice,
  getStoredToken,
} from "@/lib/api";
import { searchPlacesForGuest } from "@/lib/guestSearch";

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
  copied?: boolean;
}

const QUICK_CHIPS: { icon: string; label: string; href?: string }[] = [
  { icon: "restaurant", label: "3 ngày ở Đà Nẵng ăn gì?" },
  { icon: "beach_access", label: "Bãi biển ở Đà Nẵng" },
  { icon: "umbrella", label: "Trời mưa: bảo tàng ở Đà Nẵng" },
  { icon: "person_pin_circle", label: "Liên hệ hướng dẫn viên", href: "/trips#guide-templates" },
];

const FOLLOWUP_CHIPS = [
  "Quán ăn ở Hà Nội",
  "Bảo tàng ở Thành phố Hồ Chí Minh",
  "Bãi biển ở Khánh Hòa",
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
  const [showcaseCopied, setShowcaseCopied] = useState(false);

  useEffect(() => {
    apiFetch<{ items: DestinationItem[]; total: number }>("/api/v1/destinations?page_size=4")
      .then((res) => {
        if (typeof res.total === "number") setTotalPois(res.total);
      })
      .catch(() => {});

    apiFetch<{ items: AdminUnitItem[] }>("/api/v1/admin-units?level_type=PROVINCE_CITY")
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
        const { items, area, category } = await searchPlacesForGuest(question, provinces, selectedProvince);
        return {
          id: turnId,
          question,
          answer:
            items.length > 0
              ? `Gợi ý ${items.length} địa điểm${category ? ` ${CATEGORY_LABELS[category].toLowerCase()}` : ""}${area ? ` tại ${area}` : ""}:`
              : `Chưa tìm thấy điểm đến phù hợp với "${question}". Bạn thử nêu rõ tỉnh, thành phố cùng loại địa điểm, hoặc xem toàn bộ trên bản đồ nhé.`,
          latencyLabel: "",
          citations: [],
          destinations: items,
          requiresLoginHint: needsAuth,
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

        if (res.refused_out_of_scope) {
          const suggestions = await runPublicDestinationFallback(false);
          if (suggestions.destinations.length > 0) {
            setTurns((prev) => [...prev, {
              ...suggestions,
              answer: `TripMind chưa có câu trả lời đã xác minh cho câu hỏi này. ${suggestions.answer}`,
            }]);
            return;
          }
        }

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

  // The sample only fills the empty state; real answers must not sit under invented ones.
  const showShowcase = turns.length === 0 && !submitting;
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
        <div className="relative z-10 w-full max-w-4xl mx-auto px-4 md:px-8 pt-8 pb-10 md:pt-10 md:pb-12 text-center flex flex-col items-center">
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
              Đặt câu hỏi về điểm đến, ẩm thực, chi phí hay phương án dự phòng thời tiết — TripMind AI trả lời kèm điểm đến để bạn đối chiếu.
            </p>
          </div>

          {/* Centered AI Prompt Input with Subtle Gradient Glow */}
          <form
            noValidate
            onSubmit={handleHeroSubmit}
            className="mt-6 w-full max-w-2xl p-[2px] rounded-full bg-gradient-to-r from-[#006591] via-[#0EA5E9] to-[#7BD0FF] shadow-xl"
          >
            <div className="bg-white rounded-full px-2.5 py-2 flex items-center gap-2 sm:gap-3">
              <div className="hidden sm:flex w-10 h-10 rounded-full items-center justify-center shrink-0 bg-[#E0F2FE] text-[#006591]">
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
                className="inline-flex items-center px-2 sm:px-3 py-1.5 rounded-full bg-[#F8FAFC] border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] hover:bg-[#F1F5F9] transition-colors shrink-0 max-w-[104px] sm:max-w-[140px] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0EA5E9]"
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
            {QUICK_CHIPS.map((chip) => {
              const className =
                "inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-white/95 hover:bg-white text-xs font-semibold text-[#0F172A] shadow-sm border border-[#E2E8F0] transition-all";
              const content = (
                <>
                  <span className="material-symbols-outlined text-[15px] text-[#0EA5E9]" aria-hidden="true">
                    {chip.icon}
                  </span>
                  <span>{chip.label}</span>
                </>
              );
              return chip.href ? (
                <Link key={chip.label} href={chip.href} className={className}>{content}</Link>
              ) : (
                <button
                  key={chip.label}
                  type="button"
                  disabled={submitting}
                  onClick={() => void submitQuestion(chip.label)}
                  className={className}
                >
                  {content}
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {/* 2. KHU VỰC HỎI ĐÁP & HIỂN THỊ CÂU TRẢ LỜI AI TRỰC TIẾP */}
      <section className="bg-[#F8FAFC] pt-2 pb-12 px-4 md:px-8">
        <div className="max-w-5xl mx-auto">
          {/* Thanh điều khiển phiên hỏi đáp gọn */}
          <div className="flex flex-wrap items-center justify-between gap-3 pb-5 border-b border-[#E2E8F0]">
            <div className="flex flex-wrap items-center gap-2">
              {showShowcase && FILTER_TABS.map((tab) => {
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
                  : "Dữ liệu 34 tỉnh"}
              </span>
            </div>
            <button
              type="button"
              onClick={handleNewConversation}
              disabled={submitting}
              className="disabled:opacity-50 inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-white border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] hover:bg-[#F1F5F9] transition-colors"
            >
              <span>Cuộc trò chuyện mới</span>
              <span className="text-sm leading-none">+</span>
            </button>
          </div>

          {/* Luồng hội thoại */}
          <div className="mt-6 space-y-6">
            {showShowcase && (
            <>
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
                    Ví dụ minh họa
                  </span>
                </div>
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
                        href="/explore?q=Cầu Rồng"
                        className="w-full py-1.5 rounded-full bg-[#F8FAFC] hover:bg-[#0EA5E9] hover:text-white border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] transition-colors text-center block"
                      >
                        Tìm trên bản đồ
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
                        href="/explore?q=Hội An"
                        className="w-full py-1.5 rounded-full bg-[#F8FAFC] hover:bg-[#0EA5E9] hover:text-white border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] transition-colors text-center block"
                      >
                        Tìm trên bản đồ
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
                        href="/explore?q=Mỹ Khê"
                        className="w-full py-1.5 rounded-full bg-[#F8FAFC] hover:bg-[#0EA5E9] hover:text-white border border-[#E2E8F0] text-xs font-semibold text-[#0F172A] transition-colors text-center block"
                      >
                        Tìm trên bản đồ
                      </Link>
                    </div>
                  </div>
                </div>
              )}

              <p className="pt-3 text-xs font-medium text-[#0F172A]/60 border-t border-[#E2E8F0]">
                Nội dung mẫu để bạn hình dung cách TripMind trả lời. Chi phí và giờ giấc chỉ mang tính tham khảo.
              </p>

              {/* Thanh hành động đáy câu trả lời */}
              <div className="pt-3 flex flex-wrap items-center justify-between gap-3 border-t border-[#E2E8F0]">
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    href="/trips"
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#0EA5E9] hover:bg-[#006591] text-white text-xs font-semibold shadow-sm transition-colors"
                  >
                    <span className="material-symbols-outlined text-[15px]">bookmark_add</span>
                    <span>Tạo lịch trình</span>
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
              </div>
            </div>

            </>
            )}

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
                      {turn.citations.length > 0 && (
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#E0F2FE] text-[#0369A1] text-[11px] font-bold">
                          <span className="material-symbols-outlined text-[13px]" aria-hidden="true">verified</span>
                          Đối chiếu từ {turn.citations.length} điểm đến
                        </span>
                      )}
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
                          href={`/explore?poi=${encodeURIComponent(cit.destination_id)}`}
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
                              Giá vé tham khảo: {formatTicketPrice(dest.estimated_ticket_price_vnd)}
                            </p>
                          </div>
                          <Link
                            href={`/explore?poi=${encodeURIComponent(dest.destination_id)}`}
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
                        <span>Tạo lịch trình</span>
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
                placeholder="Đặt câu hỏi khác, nhớ nêu tỉnh hoặc thành phố..."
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
