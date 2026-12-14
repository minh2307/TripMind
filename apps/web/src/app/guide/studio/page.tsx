"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  AdminUnitItem,
  ApiError,
  apiFetch,
  DailyWeatherResponse,
  DestinationItem,
  formatVnd,
  HourlyWeatherResponse,
  isOutdoorCategory,
} from "@/lib/api";
import { isGuideRole, useAuth } from "@/lib/auth";
import { HourlyWeatherStrip } from "@/components/WeatherStrip";
import { FieldError } from "@/components/FieldError";
import {
  FieldErrors,
  hasValidationErrors,
  validateIsoDate,
  validateOptionalText,
  validateRequiredText,
  validateTimeHHMM,
  validateUuid,
} from "@/lib/validation";

interface CommissionSummary {
  guide_user_id: string;
  is_verified_local_guide: boolean;
  commission_tier: string;
  share_rate_pct: number;
  attribution_window_days: number;
  settlement_cycle: string;
  min_payout_vnd: number;
  payout_eligible: boolean;
  total_valid_clicks: number;
  total_blocked_self_clicks: number;
  total_guide_share_vnd: number;
  by_service_group: {
    service_group: string;
    valid_clicks: number;
    blocked_self_clicks: number;
    net_commission_vnd: number;
    guide_share_vnd: number;
  }[];
}

interface GuideTemplate {
  id: string;
  province_code: string;
  title: string;
  description: string | null;
  clone_count: number;
}

export default function GuideStudioPage() {
  const { user, token, loading: authLoading } = useAuth();
  const [summary, setSummary] = useState<CommissionSummary | null>(null);
  const [templates, setTemplates] = useState<GuideTemplate[]>([]);
  const [provinces, setProvinces] = useState<AdminUnitItem[]>([]);
  const [pois, setPois] = useState<DestinationItem[]>([]);
  const [activeNav, setActiveNav] = useState<"overview" | "templates" | "live" | "micro">(
    "overview"
  );

  // Publish template
  const [showCreateTpl, setShowCreateTpl] = useState(false);
  const [provinceCode, setProvinceCode] = useState("48");
  const [tplTitle, setTplTitle] = useState("");
  const [tplDesc, setTplDesc] = useState("");
  const [selectedPoiId, setSelectedPoiId] = useState("");

  // Live Itinerary Plan B
  const [liveItinId, setLiveItinId] = useState("");
  const [planBPoiId, setPlanBPoiId] = useState("");
  const [pickupLabel, setPickupLabel] = useState("Cổng A - Chùa Cầu • 15.8770, 108.3260");
  const [meetingTime, setMeetingTime] = useState("15:30");
  const [liveWeather, setLiveWeather] = useState<HourlyWeatherResponse | null>(null);
  const [liveWeatherLoading, setLiveWeatherLoading] = useState(false);

  // Micro-tour Inquiry
  const [inqProvince, setInqProvince] = useState("48");
  const [inqDate, setInqDate] = useState("2026-12-25");
  const [inqMsg, setInqMsg] = useState("Cần HDV bản địa dẫn 4 khách tham quan Phố cổ 3 giờ.");
  const [inqWeather, setInqWeather] = useState<DailyWeatherResponse | null>(null);

  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [tplErrors, setTplErrors] = useState<FieldErrors<"title" | "provinceCode" | "poiId" | "desc">>({});
  const [planBErrors, setPlanBErrors] = useState<FieldErrors<"liveItinId" | "planBPoiId" | "pickupLabel" | "meetingTime">>({});
  const [inqErrors, setInqErrors] = useState<FieldErrors<"province" | "date" | "message">>({});

  const loadStudio = useCallback(async () => {
    try {
      const [provRes, poiRes, tplRes] = await Promise.all([
        apiFetch<{ items: AdminUnitItem[] }>("/api/v1/admin-units?level_type=PROVINCE_CITY"),
        apiFetch<{ items: DestinationItem[] }>("/api/v1/destinations?page_size=25"),
        apiFetch<{ items: GuideTemplate[] }>("/api/v1/guide/templates"),
      ]);
      setProvinces(provRes.items || []);
      setPois(poiRes.items || []);
      if (poiRes.items?.length) {
        setSelectedPoiId(poiRes.items[0].destination_id);
        setPlanBPoiId(poiRes.items[Math.min(1, poiRes.items.length - 1)].destination_id);
      }
      setTemplates(tplRes.items || []);
    } catch {
      // ignore
    }

    if (!token || !isGuideRole(user?.role)) return;
    try {
      const sum = await apiFetch<CommissionSummary>("/api/v1/guide/commission-summary");
      setSummary(sum);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tải bảng hoa hồng.");
    }
  }, [token, user?.role]);

  useEffect(() => {
    if (!authLoading) {
      void loadStudio();
    }
  }, [authLoading, loadStudio]);

  useEffect(() => {
    const coordMatch = pickupLabel.match(/(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)/);
    const selectedPoi = pois.find((p) => p.destination_id === planBPoiId);
    const query = coordMatch
      ? `lat=${encodeURIComponent(coordMatch[1])}&lng=${encodeURIComponent(coordMatch[2])}`
      : selectedPoi
        ? `lat=${selectedPoi.latitude}&lng=${selectedPoi.longitude}`
        : `province_code=${encodeURIComponent(provinceCode || "48")}`;
    setLiveWeatherLoading(true);
    apiFetch<HourlyWeatherResponse>(`/api/v1/weather/forecast?${query}&mode=hourly&hours=8`)
      .then((res) => setLiveWeather(res))
      .catch(() => {})
      .finally(() => setLiveWeatherLoading(false));
  }, [pickupLabel, planBPoiId, pois, provinceCode]);

  useEffect(() => {
    if (!inqProvince.trim() || !/^\d{4}-\d{2}-\d{2}$/.test(inqDate)) return;
    apiFetch<DailyWeatherResponse>(
      `/api/v1/weather/forecast?province_code=${encodeURIComponent(inqProvince.trim())}&start_date=${inqDate}&end_date=${inqDate}&mode=daily`
    )
      .then((res) => setInqWeather(res))
      .catch(() => setInqWeather(null));
  }, [inqProvince, inqDate]);

  async function handlePublishTemplate(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setToast(null);
    const nextErrors: FieldErrors<"title" | "provinceCode" | "poiId" | "desc"> = {
      title: validateRequiredText(tplTitle, "tên lịch trình", { min: 2, max: 200 }),
      provinceCode: validateRequiredText(provinceCode, "tỉnh/thành", { min: 1, max: 30 }),
      poiId: validateUuid(selectedPoiId, "điểm khởi hành"),
      desc: validateOptionalText(tplDesc, "mô tả kinh nghiệm", 1000),
    };
    if (hasValidationErrors(nextErrors)) {
      setTplErrors(nextErrors);
      return;
    }
    setTplErrors({});
    try {
      await apiFetch("/api/v1/guide/templates", {
        method: "POST",
        body: JSON.stringify({
          province_code: provinceCode.trim(),
          title: tplTitle.trim(),
          description: tplDesc.trim() || null,
          stops: [
            {
              destination_id: selectedPoiId,
              day_number: 1,
              time_slot: "08:30",
              note: "Điểm khởi hành chuẩn Gold DB",
            },
          ],
          is_published: true,
        }),
      });
      setTplTitle("");
      setTplDesc("");
      setShowCreateTpl(false);
      setToast("Đã xuất bản Lịch trình Thổ địa thành công.");
      await loadStudio();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi xuất bản lịch trình.");
    }
  }

  async function handlePushLivePlanB(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setToast(null);
    const nextErrors: FieldErrors<"liveItinId" | "planBPoiId" | "pickupLabel" | "meetingTime"> = {
      liveItinId: validateUuid(liveItinId, "ID Live Itinerary"),
      planBPoiId: validateUuid(planBPoiId, "điểm thay thế Plan B"),
      pickupLabel: validateRequiredText(pickupLabel, "tọa độ / cổng đón", { min: 2, max: 200 }),
      meetingTime: validateTimeHHMM(meetingTime, "giờ hẹn đón", true),
    };
    if (hasValidationErrors(nextErrors)) {
      setPlanBErrors(nextErrors);
      return;
    }
    setPlanBErrors({});
    try {
      const res = await apiFetch<{ version: number }>(
        `/api/v1/guide/live-itineraries/${liveItinId.trim()}/plan-b`,
        {
          method: "POST",
          body: JSON.stringify({
            stop_index: 0,
            plan_b_destination_id: planBPoiId,
            reason: "Cập nhật Plan B một chạm từ Guide Studio",
            pickup_pin_lat: 15.877,
            pickup_pin_lng: 108.326,
            pickup_pin_label: pickupLabel.trim(),
            meeting_time_text: meetingTime.trim(),
          }),
        }
      );
      setToast(`Đã đồng bộ Live Itinerary lên v${res.version} tới toàn đoàn.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi đồng bộ Live Itinerary.");
    }
  }

  async function handleMicroTourInquiry(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setToast(null);
    if (!user?.id) return;
    const nextErrors: FieldErrors<"province" | "date" | "message"> = {
      province: validateRequiredText(inqProvince, "mã tỉnh", { min: 1, max: 30 }),
      date: validateIsoDate(inqDate, "ngày dự kiến"),
      message: validateRequiredText(inqMsg, "nội dung yêu cầu", { min: 3, max: 1000 }),
    };
    if (hasValidationErrors(nextErrors)) {
      setInqErrors(nextErrors);
      return;
    }
    setInqErrors({});
    try {
      const res = await apiFetch<{ non_ota_notice: string }>(
        "/api/v1/guide/micro-tour-inquiries",
        {
          method: "POST",
          body: JSON.stringify({
            guide_user_id: user.id,
            province_code: inqProvince.trim(),
            preferred_date: inqDate.trim(),
            group_size: 4,
            message: inqMsg.trim(),
          }),
        }
      );
      setToast(res.non_ota_notice);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi gửi yêu cầu Micro-tour.");
    }
  }

  if (!authLoading && (!user || !isGuideRole(user.role))) {
    const orderedPlanBPois = [...pois].sort((a, b) => {
    if (!liveWeather?.has_rain_warning) return 0;
    return Number(isOutdoorCategory(a.category)) - Number(isOutdoorCategory(b.category));
  });
  const meetingHourMatch = meetingTime.trim().match(/^(\d{1,2}):/);
  const meetingHour = meetingHourMatch ? meetingHourMatch[1].padStart(2, "0") : "";
  const matchingRainSlot = meetingHour
    ? liveWeather?.slots.find((s) => s.is_rain_warning && s.time.startsWith(`${meetingHour}:`))
    : undefined;
  const firstRainSlot = matchingRainSlot || liveWeather?.slots.find((s) => s.is_rain_warning);
  const inqDay = inqWeather?.days?.[0];

  return (
      <div className="max-w-lg mx-auto my-12 rounded-2xl border border-tertiary-fixed-dim bg-tertiary-fixed p-8 text-center">
        <span className="material-symbols-outlined text-4xl text-tertiary">verified_user</span>
        <h1 className="mt-3 font-headline-sm text-on-tertiary-fixed">
          Yêu cầu quyền TOUR_GUIDE
        </h1>
        <p className="mt-1 text-body-md text-on-tertiary-fixed-variant">
          Đăng nhập bằng tài khoản Hướng dẫn viên (`guide@tripmind.vn`) để truy cập Guide Studio.
        </p>
        <Link
          href="/login"
          className="mt-4 inline-block rounded-lg bg-tertiary-container px-5 py-2.5 text-body-sm font-semibold text-on-tertiary"
        >
          Đăng nhập ngay
        </Link>
      </div>
    );
  }

  const totalClones = templates.reduce((acc, t) => acc + (t.clone_count || 0), 0);
  const minPayoutPct = summary
    ? Math.min(
        100,
        Math.round((summary.total_guide_share_vnd / Math.max(1, summary.min_payout_vnd)) * 100)
      )
    : 0;

  const orderedPlanBPois = [...pois].sort((a, b) => {
    if (!liveWeather?.has_rain_warning) return 0;
    return Number(isOutdoorCategory(a.category)) - Number(isOutdoorCategory(b.category));
  });
  const meetingHourMatch = meetingTime.trim().match(/^(\d{1,2}):/);
  const meetingHour = meetingHourMatch ? meetingHourMatch[1].padStart(2, "0") : "";
  const matchingRainSlot = meetingHour
    ? liveWeather?.slots.find((s) => s.is_rain_warning && s.time.startsWith(`${meetingHour}:`))
    : undefined;
  const firstRainSlot = matchingRainSlot || liveWeather?.slots.find((s) => s.is_rain_warning);
  const inqDay = inqWeather?.days?.[0];

  return (
    <div className="flex w-full min-h-[calc(100vh-4rem)]">
      {/* Left Sidebar (240px — exact Stitch) */}
      <aside className="w-60 shrink-0 hidden lg:flex flex-col bg-surface-container-lowest border-r border-outline-variant p-4 justify-between">
        <div className="space-y-1">
          <p className="px-3 py-2 font-mono-sm text-mono-sm text-outline uppercase tracking-wider">
            Studio Điều phối
          </p>
          {[
            { id: "overview", icon: "payments", label: "Tổng quan hoa hồng" },
            { id: "templates", icon: "map", label: "Lịch trình thổ địa" },
            { id: "live", icon: "sensors", label: "Lịch trình sống (Live)" },
            { id: "micro", icon: "inbox", label: "Yêu cầu Micro-tour" },
          ].map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveNav(item.id as typeof activeNav)}
              className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg font-body-md text-body-md transition-colors ${
                activeNav === item.id
                  ? "bg-primary-fixed text-on-primary-fixed font-semibold"
                  : "text-on-surface-variant hover:bg-surface-container-low hover:text-primary"
              }`}
            >
              <span className="material-symbols-outlined text-[20px]">{item.icon}</span>
              <span>{item.label}</span>
            </button>
          ))}
        </div>

        <div className="p-3.5 rounded-xl bg-surface-container-low border border-outline-variant">
          <div className="flex items-center gap-2 text-primary font-body-sm font-semibold mb-1">
            <span className="material-symbols-outlined text-[16px]">shield</span>
            <span>Non-OTA Affiliate</span>
          </div>
          <p className="font-body-sm text-on-surface-variant">
            Hệ thống đối soát tự động T+45. Không thu phí sàn trên Micro-tour.
          </p>
        </div>
      </aside>

      {/* Main Dashboard Content */}
      <div className="flex-1 p-4 md:p-6 overflow-x-hidden space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h1 className="font-headline-md text-headline-md text-on-surface">
              Tổng quan hoa hồng &amp; Điều phối Live
            </h1>
            <p className="font-body-md text-body-md text-on-surface-variant mt-0.5">
              Theo dõi hiệu suất Last-Click 7 ngày, trạng thái đoàn đang chạy và yêu cầu chặng ngắn.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {summary && (
              <span className="px-3 py-1.5 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-mono-sm font-semibold">
                {summary.is_verified_local_guide
                  ? "Thổ địa xác thực • 45%"
                  : "HDV Thường • 35%"}
              </span>
            )}
            <button
              type="button"
              onClick={() => setShowCreateTpl((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-tertiary-container text-on-tertiary font-body-sm font-semibold hover:bg-tertiary transition-colors"
            >
              <span className="material-symbols-outlined text-[16px]">add</span>
              <span>Tạo Lịch trình thổ địa</span>
            </button>
          </div>
        </div>

        {error && (
          <div className="rounded-xl border border-error bg-error-container p-3 text-body-sm text-on-error-container">
            {error}
          </div>
        )}
        {toast && (
          <div className="rounded-xl border border-primary-fixed-dim bg-primary-fixed p-3 text-body-sm font-medium text-on-primary-fixed-variant">
            {toast}
          </div>
        )}

        {/* Create Template Drawer */}
        {showCreateTpl && (
          <form
            noValidate
            onSubmit={handlePublishTemplate}
            className="bg-surface-container-lowest border border-primary-container rounded-xl p-5 space-y-3"
          >
            <h2 className="font-headline-sm text-on-surface">
              Xuất bản Lịch trình Thổ địa (100% Gold POI)
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-start">
              <div>
                <input
                  type="text"
                  aria-label="Tên lịch trình thổ địa"
                  value={tplTitle}
                  onChange={(e) => {
                    setTplTitle(e.target.value);
                    if (tplErrors.title) setTplErrors((prev) => ({ ...prev, title: undefined }));
                  }}
                  aria-invalid={Boolean(tplErrors.title)}
                  placeholder="Tên lịch trình (VD: Hội An Phố cổ 1 ngày)"
                  className={`w-full h-10 px-3 rounded-lg border bg-white text-body-sm ${
                    tplErrors.title ? "border-error" : "border-outline-variant"
                  }`}
                />
                <FieldError message={tplErrors.title} className="mt-1 text-xs font-medium text-error" />
              </div>
              <div>
                <select
                  aria-label="Tỉnh thành lịch trình"
                  value={provinceCode}
                  onChange={(e) => {
                    setProvinceCode(e.target.value);
                    if (tplErrors.provinceCode) {
                      setTplErrors((prev) => ({ ...prev, provinceCode: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(tplErrors.provinceCode)}
                  className={`w-full h-10 px-3 rounded-lg border bg-white text-body-sm ${
                    tplErrors.provinceCode ? "border-error" : "border-outline-variant"
                  }`}
                >
                  {provinces.map((p) => (
                    <option key={p.id} value={p.unit_code}>
                      {p.unit_code} — {p.name}
                    </option>
                  ))}
                </select>
                <FieldError message={tplErrors.provinceCode} className="mt-1 text-xs font-medium text-error" />
              </div>
              <div>
                <select
                  aria-label="Điểm khởi hành"
                  value={selectedPoiId}
                  onChange={(e) => {
                    setSelectedPoiId(e.target.value);
                    if (tplErrors.poiId) setTplErrors((prev) => ({ ...prev, poiId: undefined }));
                  }}
                  aria-invalid={Boolean(tplErrors.poiId)}
                  className={`w-full h-10 px-3 rounded-lg border bg-white text-body-sm ${
                    tplErrors.poiId ? "border-error" : "border-outline-variant"
                  }`}
                >
                  <option value="">-- Chọn điểm khởi hành --</option>
                  {pois.map((p) => (
                    <option key={p.destination_id} value={p.destination_id}>
                      {p.canonical_name}
                    </option>
                  ))}
                </select>
                <FieldError message={tplErrors.poiId} className="mt-1 text-xs font-medium text-error" />
              </div>
            </div>
            <div className="flex items-start gap-2">
              <div className="flex-1">
                <input
                  type="text"
                  aria-label="Mô tả kinh nghiệm bản địa"
                  value={tplDesc}
                  onChange={(e) => {
                    setTplDesc(e.target.value);
                    if (tplErrors.desc) setTplErrors((prev) => ({ ...prev, desc: undefined }));
                  }}
                  aria-invalid={Boolean(tplErrors.desc)}
                  placeholder="Mô tả kinh nghiệm bản địa..."
                  className={`w-full h-10 px-3 rounded-lg border bg-white text-body-sm ${
                    tplErrors.desc ? "border-error" : "border-outline-variant"
                  }`}
                />
                <FieldError message={tplErrors.desc} className="mt-1 text-xs font-medium text-error" />
              </div>
              <button
                type="submit"
                className="px-5 h-10 rounded-lg bg-tertiary-container text-on-tertiary text-body-sm font-semibold hover:bg-tertiary"
              >
                Xuất bản
              </button>
            </div>
          </form>
        )}

        {/* 1. Top KPI Row (4 Metric Cards) */}
        <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2 mb-3">
              <span className="font-body-sm text-on-surface-variant">Hoa hồng dự kiến (T+45)</span>
              <span className="material-symbols-outlined text-primary text-[18px]">
                account_balance_wallet
              </span>
            </div>
            <div className="font-mono-lg text-on-surface tabular-nums">
              {summary ? formatVnd(summary.total_guide_share_vnd) : "0 ₫"}
            </div>
            <div className="mt-3">
              <div className="flex items-center justify-between font-mono-sm text-on-surface-variant mb-1.5">
                <span>Ngưỡng rút 200.000 ₫</span>
                <span className="text-primary font-semibold">{minPayoutPct}%</span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-surface-container-high overflow-hidden">
                <div
                  className="h-full bg-primary-container rounded-full"
                  style={{ width: `${minPayoutPct}%` }}
                />
              </div>
            </div>
          </div>

          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2 mb-3">
              <span className="font-body-sm text-on-surface-variant">Tỷ lệ chia sẻ hiện tại</span>
              <span className="material-symbols-outlined text-primary text-[18px]">percent</span>
            </div>
            <div className="font-mono-lg text-on-surface tabular-nums">
              {summary?.share_rate_pct ?? 35}% Net Commission
            </div>
            <div className="mt-3">
              <span className="px-2.5 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed font-mono-sm">
                {summary?.is_verified_local_guide ? "Thổ địa xác thực" : "HDV Thường"}
              </span>
            </div>
          </div>

          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2 mb-3">
              <span className="font-body-sm text-on-surface-variant">
                Click hợp lệ (7 ngày Last-Click)
              </span>
              <span className="material-symbols-outlined text-primary text-[18px]">ads_click</span>
            </div>
            <div className="font-mono-lg text-on-surface tabular-nums">
              {summary?.total_valid_clicks ?? 0} clicks
            </div>
            <div className="mt-3">
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-secondary-fixed text-on-secondary-fixed font-mono-sm">
                <span className="material-symbols-outlined text-[13px]">check_circle</span>
                {summary?.total_blocked_self_clicks ?? 0} self-click đã loại trừ
              </span>
            </div>
          </div>

          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2 mb-3">
              <span className="font-body-sm text-on-surface-variant">
                Lịch trình &amp; Lượt Clone
              </span>
              <span className="material-symbols-outlined text-primary text-[18px]">
                content_copy
              </span>
            </div>
            <div className="font-mono-lg text-on-surface tabular-nums">{totalClones} lượt</div>
            <div className="mt-3 font-body-sm text-on-surface-variant">
              Trên {templates.length} lịch trình đã xuất bản
            </div>
          </div>
        </section>

        {/* 2. Live Itinerary Control Room Card */}
        <section className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-5 border-b border-outline-variant">
            <div className="flex items-center gap-3">
              <span className="w-2.5 h-2.5 rounded-full bg-tertiary-container animate-pulse shrink-0" />
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-headline-sm text-on-surface">Điều phối Lịch trình sống</h2>
                  <span className="px-2.5 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed font-mono-sm">
                    Live Plan B Sync
                  </span>
                </div>
                <p className="font-body-md text-on-surface-variant mt-0.5">
                  Đổi điểm dừng Plan B một chạm, ghim tọa độ cổng đón &amp; đồng bộ tức thì tới link
                  chia sẻ của khách.
                </p>
              </div>
            </div>
          </div>

          <div className="pt-4">
            <HourlyWeatherStrip
              weather={liveWeather}
              loading={liveWeatherLoading}
              highlightTime={meetingTime}
            />
          </div>

          <form noValidate onSubmit={handlePushLivePlanB} className="grid grid-cols-1 lg:grid-cols-12 gap-6 pt-4">
            <div className="lg:col-span-7 space-y-3">
              <div>
                <label className="block font-body-sm font-semibold text-on-surface mb-1">
                  ID Live Itinerary (từ bản clone của khách)
                </label>
                <input
                  type="text"
                  aria-label="ID Live Itinerary"
                  value={liveItinId}
                  onChange={(e) => {
                    setLiveItinId(e.target.value);
                    if (planBErrors.liveItinId) {
                      setPlanBErrors((prev) => ({ ...prev, liveItinId: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(planBErrors.liveItinId)}
                  placeholder="UUID Live Itinerary..."
                  className={`w-full h-10 px-3 rounded-lg border bg-surface font-mono-sm ${
                    planBErrors.liveItinId ? "border-error" : "border-outline-variant"
                  }`}
                />
                <FieldError message={planBErrors.liveItinId} className="mt-1 text-xs font-medium text-error" />
              </div>
              <div>
                <label className="block font-body-sm font-semibold text-on-surface mb-1">
                  Điểm thay thế Plan B (Gold DB)
                </label>
                <select
                  aria-label="Điểm thay thế Plan B"
                  value={planBPoiId}
                  onChange={(e) => {
                    setPlanBPoiId(e.target.value);
                    if (planBErrors.planBPoiId) {
                      setPlanBErrors((prev) => ({ ...prev, planBPoiId: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(planBErrors.planBPoiId)}
                  className={`w-full h-10 px-3 rounded-lg border bg-white text-body-sm ${
                    planBErrors.planBPoiId ? "border-error" : "border-outline-variant"
                  }`}
                >
                  <option value="">-- Chọn điểm thay thế --</option>
                  {orderedPlanBPois.map((p) => (
                    <option key={p.destination_id} value={p.destination_id}>
                      {liveWeather?.has_rain_warning && !isOutdoorCategory(p.category) ? "[Trong nhà] " : ""}
                      {p.canonical_name} (Tỉnh {p.province_code})
                    </option>
                  ))}
                </select>
                <FieldError message={planBErrors.planBPoiId} className="mt-1 text-xs font-medium text-error" />
              </div>
            </div>

            <div className="lg:col-span-5 space-y-3 bg-surface-container-low border border-outline-variant rounded-xl p-4">
              <h3 className="font-body-md font-semibold text-on-surface">Điều phối nhanh</h3>
              {firstRainSlot && (
                <div className="rounded-lg border border-tertiary-fixed-dim bg-tertiary-fixed/70 px-3 py-2 text-[12px] font-medium text-on-tertiary-fixed-variant">
                  Dự báo mưa {firstRainSlot.precip_prob_pct ?? ""}% lúc {firstRainSlot.time} quanh điểm đón — Nên chuyển sang điểm trong nhà.
                </div>
              )}
              <div>
                <input
                  type="text"
                  aria-label="Ghim tọa độ cổng đón"
                  value={pickupLabel}
                  onChange={(e) => {
                    setPickupLabel(e.target.value);
                    if (planBErrors.pickupLabel) {
                      setPlanBErrors((prev) => ({ ...prev, pickupLabel: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(planBErrors.pickupLabel)}
                  placeholder="Ghim tọa độ cổng đón..."
                  className={`w-full h-10 px-3 rounded-lg bg-white border font-mono-sm ${
                    planBErrors.pickupLabel ? "border-error" : "border-outline-variant"
                  }`}
                />
                <FieldError message={planBErrors.pickupLabel} className="mt-1 text-xs font-medium text-error" />
              </div>
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    aria-label="Giờ hẹn đón"
                    value={meetingTime}
                    onChange={(e) => {
                      setMeetingTime(e.target.value);
                      if (planBErrors.meetingTime) {
                        setPlanBErrors((prev) => ({ ...prev, meetingTime: undefined }));
                      }
                    }}
                    aria-invalid={Boolean(planBErrors.meetingTime)}
                    placeholder="15:30"
                    className={`w-28 h-10 px-3 rounded-lg bg-white border font-mono-sm ${
                      planBErrors.meetingTime ? "border-error" : "border-outline-variant"
                    }`}
                  />
                  <button
                    type="submit"
                    className="flex-1 h-10 px-4 rounded-lg bg-tertiary-container hover:bg-tertiary text-on-tertiary text-body-sm font-semibold"
                  >
                    Đổi Plan B &amp; Đồng bộ ngay
                  </button>
                </div>
                <FieldError message={planBErrors.meetingTime} className="text-xs font-medium text-error" />
              </div>
            </div>
          </form>
        </section>

        {/* 3. Bottom 2-Column Split: 4-Group Affiliate Table + Micro-tour Non-OTA */}
        <section className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          <div className="xl:col-span-7 bg-surface-container-lowest border border-outline-variant rounded-xl p-5">
            <h2 className="font-headline-sm text-on-surface">
              Phân bổ doanh thu Affiliate 4 nhóm (Non-OTA)
            </h2>
            <p className="font-body-sm text-on-surface-variant mt-0.5 mb-4">
              Đối soát Last-Click 7 ngày • {summary?.settlement_cycle || "T+45"}
            </p>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-outline-variant font-body-sm text-on-surface-variant">
                    <th className="py-3 pr-4 font-medium">Nhóm dịch vụ</th>
                    <th className="py-3 px-3 text-right font-medium">Clicks hợp lệ</th>
                    <th className="py-3 px-3 text-right font-medium">Self-click chặn</th>
                    <th className="py-3 px-3 text-right font-medium">Net Commission</th>
                    <th className="py-3 pl-3 text-right font-medium">Phần HDV</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant font-body-md">
                  {(summary?.by_service_group || []).length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-6 text-center text-on-surface-variant">
                        Chưa phát sinh click affiliate.
                      </td>
                    </tr>
                  ) : (
                    summary?.by_service_group.map((g) => (
                      <tr key={g.service_group} className="h-12">
                        <td className="py-3 pr-4 font-mono-md font-semibold text-on-surface">
                          {g.service_group}
                        </td>
                        <td className="py-3 px-3 text-right font-mono-md tabular-nums">
                          {g.valid_clicks}
                        </td>
                        <td className="py-3 px-3 text-right font-mono-md text-error tabular-nums">
                          {g.blocked_self_clicks}
                        </td>
                        <td className="py-3 px-3 text-right font-mono-md tabular-nums">
                          {formatVnd(g.net_commission_vnd)}
                        </td>
                        <td className="py-3 pl-3 text-right font-mono-md text-primary font-semibold tabular-nums">
                          {formatVnd(g.guide_share_vnd)}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="xl:col-span-5 bg-surface-container-lowest border border-outline-variant rounded-xl p-5 space-y-4">
            <div>
              <h2 className="font-headline-sm text-on-surface">Yêu cầu thuê HDV chặng ngắn</h2>
              <p className="font-body-sm text-on-surface-variant mt-0.5">
                Micro-tour • Non-OTA (Không qua cổng thanh toán)
              </p>
            </div>
            <form noValidate onSubmit={handleMicroTourInquiry} className="space-y-2.5 bg-surface-container-low p-4 rounded-xl border border-outline-variant">
              <div className="grid grid-cols-2 gap-2 items-start">
                <div>
                  <input
                    type="text"
                    aria-label="Mã tỉnh Micro-tour"
                    value={inqProvince}
                    onChange={(e) => {
                      setInqProvince(e.target.value);
                      if (inqErrors.province) setInqErrors((prev) => ({ ...prev, province: undefined }));
                    }}
                    aria-invalid={Boolean(inqErrors.province)}
                    placeholder="Mã tỉnh (vd: 48)"
                    className={`w-full h-9 px-3 rounded-lg border bg-white font-mono-sm ${
                      inqErrors.province ? "border-error" : "border-outline-variant"
                    }`}
                  />
                  <FieldError message={inqErrors.province} className="mt-1 text-[11px] font-medium text-error" />
                </div>
                <div>
                  <input
                    type="date"
                    aria-label="Ngày dự kiến Micro-tour"
                    value={inqDate}
                    onChange={(e) => {
                      setInqDate(e.target.value);
                      if (inqErrors.date) setInqErrors((prev) => ({ ...prev, date: undefined }));
                    }}
                    aria-invalid={Boolean(inqErrors.date)}
                    className={`w-full h-9 px-3 rounded-lg border bg-white font-mono-sm ${
                      inqErrors.date ? "border-error" : "border-outline-variant"
                    }`}
                  />
                  <FieldError message={inqErrors.date} className="mt-1 text-[11px] font-medium text-error" />
                </div>
              </div>
              {inqWeather && (
                <div className="rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-1.5 font-mono-sm text-[11px] text-on-surface-variant flex items-center gap-1.5">
                  <span className="material-symbols-outlined text-[15px] text-primary-container">
                    {inqDay?.is_rain_warning ? "rainy" : "partly_cloudy_day"}
                  </span>
                  {inqDay ? (
                    <span>
                      {inqDate} (Tỉnh {inqProvince}): {inqDay.condition_label},{" "}
                      {inqDay.temp_min_c !== null && inqDay.temp_max_c !== null
                        ? `${Math.round(inqDay.temp_min_c)}–${Math.round(inqDay.temp_max_c)}°C`
                        : "—"}
                      {inqDay.precip_prob_pct !== null ? ` • ${inqDay.precip_prob_pct}% mưa` : ""}
                    </span>
                  ) : (
                    <span>{inqWeather.message || "Chưa có dữ liệu dự báo cho ngày này."}</span>
                  )}
                </div>
              )}
              <div>
                <textarea
                  rows={2}
                  aria-label="Nội dung yêu cầu Micro-tour"
                  value={inqMsg}
                  onChange={(e) => {
                    setInqMsg(e.target.value);
                    if (inqErrors.message) setInqErrors((prev) => ({ ...prev, message: undefined }));
                  }}
                  aria-invalid={Boolean(inqErrors.message)}
                  placeholder="Nhập mô tả yêu cầu Micro-tour..."
                  className={`w-full p-2.5 rounded-lg border bg-white text-body-sm ${
                    inqErrors.message ? "border-error" : "border-outline-variant"
                  }`}
                />
                <FieldError message={inqErrors.message} className="mt-1 text-[11px] font-medium text-error" />
              </div>
              <button
                type="submit"
                className="w-full py-2 rounded-lg bg-tertiary-container hover:bg-tertiary text-on-tertiary text-body-sm font-semibold"
              >
                Gửi yêu cầu Micro-tour (Non-OTA)
              </button>
            </form>

            <div className="space-y-2">
              <h3 className="text-body-sm font-semibold text-on-surface">
                Lịch trình đã xuất bản ({templates.length})
              </h3>
              {templates.slice(0, 4).map((t) => (
                <div
                  key={t.id}
                  className="flex items-center justify-between p-2.5 rounded-lg bg-surface border border-outline-variant text-body-sm"
                >
                  <span className="font-medium text-on-surface truncate">{t.title}</span>
                  <span className="font-mono-sm text-primary shrink-0">
                    {t.clone_count} clones
                  </span>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
