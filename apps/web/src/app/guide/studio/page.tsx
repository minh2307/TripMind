"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  AdminUnitItem,
  ApiError,
  apiFetch,
  DestinationItem,
  formatDate,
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
  validateInt,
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
  estimated_click_commission_vnd?: number;
  pending_maturity_vnd?: number;
  mature_unpaid_vnd?: number;
  paid_out_vnd?: number;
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
  is_published: boolean;
}

const inquiryLabels = {
  PENDING: "Chờ liên hệ",
  CONTACTED: "Đã liên hệ",
  ACCEPTED: "Đã chấp nhận",
  DECLINED: "Đã từ chối",
} as const;
type InquiryStatus = keyof typeof inquiryLabels;
interface Inquiry {
  id: string;
  preferred_date: string;
  group_size: number;
  message: string;
  status: InquiryStatus;
  guide_response_note?: string;
}
const emptyTemplateStop = { destination_id: "", day_number: "1", time_slot: "09:00" };

interface LiveItinerary {
  id: string;
  title: string;
  version: number;
  active_stops_json: { destination_id: string; canonical_name: string }[];
  pickup_pin_lat?: number | null;
  pickup_pin_lng?: number | null;
  pickup_pin_label?: string | null;
  meeting_time_text?: string | null;
  checklist_json?: { label: string; done: boolean }[];
  meeting_reminder_text?: string | null;
  meeting_reminder_at?: string | null;
}

const SERVICE_LABELS: Record<string, string> = {
  HOTEL: "Lưu trú",
  FOOD: "Ăn uống",
  ACTIVITY: "Vé và hoạt động",
  TRANSPORT: "Di chuyển",
};

export default function GuideStudioPage() {
  const { user, token, loading: authLoading } = useAuth();
  const [summary, setSummary] = useState<CommissionSummary | null>(null);
  const [templates, setTemplates] = useState<GuideTemplate[]>([]);
  const [provinces, setProvinces] = useState<AdminUnitItem[]>([]);
  const [pois, setPois] = useState<DestinationItem[]>([]);
  const [activeNav, setActiveNav] = useState<"overview" | "live" | "revenue" | "inbox" | "templates">(
    "overview"
  );

  // Publish template
  const [showCreateTpl, setShowCreateTpl] = useState(false);
  const [provinceCode, setProvinceCode] = useState("48");
  const [tplTitle, setTplTitle] = useState("");
  const [tplDesc, setTplDesc] = useState("");
  const [templateStops, setTemplateStops] = useState([emptyTemplateStop]);
  const [templatePois, setTemplatePois] = useState<DestinationItem[]>([]);
  const [publishing, setPublishing] = useState(false);

  // Live Itinerary Plan B
  const [liveItinId, setLiveItinId] = useState("");
  const [liveChoices, setLiveChoices] = useState<Pick<LiveItinerary, "id" | "title">[]>([]);
  const [liveRecord, setLiveRecord] = useState<LiveItinerary | null>(null);
  const [stopIndex, setStopIndex] = useState("");
  const [liveReload, setLiveReload] = useState(0);
  const [savingLive, setSavingLive] = useState(false);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [planBPoiId, setPlanBPoiId] = useState("");
  const [pickupLabel, setPickupLabel] = useState("");
  const [pickupCoords, setPickupCoords] = useState({ lat: "", lng: "" });
  const [meetingTime, setMeetingTime] = useState("");
  const [reminder, setReminder] = useState("");
  const [checklistText, setChecklistText] = useState("");
  const [doneLabels, setDoneLabels] = useState<string[]>([]);
  const [liveWeather, setLiveWeather] = useState<HourlyWeatherResponse | null>(null);
  const [liveWeatherLoading, setLiveWeatherLoading] = useState(false);

  const [inquiries, setInquiries] = useState<Inquiry[] | null>(null);
  const [inboxError, setInboxError] = useState<string | null>(null);
  const [updatingInquiry, setUpdatingInquiry] = useState<string | null>(null);

  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [tplErrors, setTplErrors] = useState<FieldErrors<"title" | "provinceCode" | "poiId" | "desc">>({});
  const [planBErrors, setPlanBErrors] = useState<FieldErrors<"liveItinId" | "planBPoiId" | "pickupLabel" | "meetingTime" | "details">>({});
  const publishedTemplates = templates.filter((template) => template.is_published);
  const checklistLabels = checklistText.split("\n").map((label) => label.trim()).filter(Boolean);
  const lat = Number(pickupCoords.lat);
  const lng = Number(pickupCoords.lng);
  const validPin = lat >= 8 && lat <= 23.5 && lng >= 102 && lng <= 110;

  const loadStudio = useCallback(async () => {
    if (!token || !isGuideRole(user?.role)) return;
    try {
      const [provRes, poiRes, tplRes] = await Promise.all([
        apiFetch<{ items: AdminUnitItem[] }>("/api/v1/admin-units?level_type=PROVINCE_CITY"),
        apiFetch<{ items: DestinationItem[] }>("/api/v1/destinations?page_size=25"),
        apiFetch<{ items: GuideTemplate[] }>("/api/v1/guide/studio/templates"),
      ]);
      setProvinces(provRes.items || []);
      setPois(poiRes.items || []);
      if (poiRes.items?.length) {
        setPlanBPoiId((current) => current || poiRes.items[Math.min(1, poiRes.items.length - 1)].destination_id);
      }
      setTemplates(tplRes.items || []);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tải lịch trình của bạn.");
    }

    try {
      const sum = await apiFetch<CommissionSummary>("/api/v1/guide/commission-summary");
      setSummary(sum);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tải bảng hoa hồng.");
    }
  }, [token, user?.role]);

  const loadInbox = useCallback(async () => {
    setInboxError(null);
    try {
      const result = await apiFetch<{ items: Inquiry[] }>("/api/v1/guide/micro-tour-inquiries");
      setInquiries(result.items);
    } catch (err) {
      setInboxError(err instanceof ApiError ? err.message : "Không thể tải yêu cầu từ du khách.");
    }
  }, []);

  useEffect(() => {
    if (!authLoading && token && isGuideRole(user?.role)) {
      void loadStudio();
      void loadInbox();
      apiFetch<{ items: Pick<LiveItinerary, "id" | "title">[] }>("/api/v1/guide/live-itineraries")
        .then((result) => setLiveChoices(result.items))
        .catch(() => setLiveError("Không thể tải danh sách lịch trình đang chia sẻ."));
    }
  }, [authLoading, token, user?.role, loadStudio, loadInbox]);

  useEffect(() => {
    setLiveRecord(null);
    setStopIndex("");
    if (!token || validateUuid(liveItinId, "mã lịch trình")) return;
    const controller = new AbortController();
    setLiveError(null);
    apiFetch<LiveItinerary>(`/api/v1/guide/live-itineraries/${encodeURIComponent(liveItinId.trim())}`, { signal: controller.signal })
      .then((record) => {
        if (controller.signal.aborted) return;
        setLiveRecord(record);
        setPickupLabel(record.pickup_pin_label ?? "");
        setPickupCoords({ lat: String(record.pickup_pin_lat ?? ""), lng: String(record.pickup_pin_lng ?? "") });
        setMeetingTime(record.meeting_time_text ?? "");
        setReminder(record.meeting_reminder_text ?? "");
        setChecklistText((record.checklist_json ?? []).map((item) => item.label).join("\n"));
        setDoneLabels((record.checklist_json ?? []).filter((item) => item.done).map((item) => item.label));
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setLiveError(err instanceof ApiError ? err.message : "Không thể tải lịch trình đang chia sẻ.");
      });
    return () => controller.abort();
  }, [liveItinId, liveReload, token]);

  useEffect(() => {
    if (!showCreateTpl || !provinceCode) return;
    const controller = new AbortController();
    setTemplatePois([]);
    apiFetch<{ items: DestinationItem[] }>(
      `/api/v1/destinations?admin_unit=${encodeURIComponent(provinceCode)}&page_size=100`,
      { signal: controller.signal }
    ).then((res) => { if (!controller.signal.aborted) setTemplatePois(res.items); })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setError(err instanceof ApiError ? err.message : "Không thể tải điểm đến.");
      });
    return () => controller.abort();
  }, [showCreateTpl, provinceCode]);

  useEffect(() => {
    const selectedPoi = pois.find((p) => p.destination_id === planBPoiId);
    const query = validPin
      ? `lat=${lat}&lng=${lng}`
      : selectedPoi
        ? `lat=${selectedPoi.latitude}&lng=${selectedPoi.longitude}`
        : null;
    if (!query) return;
    const controller = new AbortController();
    setLiveWeatherLoading(true);
    apiFetch<HourlyWeatherResponse>(`/api/v1/weather/forecast?${query}&mode=hourly&hours=8`, { signal: controller.signal })
      .then((res) => { if (!controller.signal.aborted) setLiveWeather(res); })
      .catch(() => {})
      .finally(() => { if (!controller.signal.aborted) setLiveWeatherLoading(false); });
    return () => controller.abort();
  }, [validPin, lat, lng, planBPoiId, pois]);

  async function handlePublishTemplate(e: FormEvent) {
    e.preventDefault();
    if (publishing) return;
    setError(null);
    setToast(null);
    const nextErrors: FieldErrors<"title" | "provinceCode" | "poiId" | "desc"> = {
      title: validateRequiredText(tplTitle, "tên lịch trình", { min: 2, max: 200 }),
      provinceCode: validateRequiredText(provinceCode, "tỉnh/thành", { min: 1, max: 30 }),
      poiId: templateStops.map((stop, index) =>
        validateUuid(stop.destination_id, `điểm đến ${index + 1}`)
        || (!templatePois.some((poi) => poi.destination_id === stop.destination_id) ? "Chọn điểm đến trong danh sách." : undefined)
        || validateInt(stop.day_number, `ngày của điểm ${index + 1}`, { min: 1, max: 30 })
        || validateTimeHHMM(stop.time_slot, `giờ của điểm ${index + 1}`, true)
      ).find(Boolean),
      desc: validateOptionalText(tplDesc, "mô tả kinh nghiệm", 1000),
    };
    if (hasValidationErrors(nextErrors)) {
      setTplErrors(nextErrors);
      return;
    }
    setTplErrors({});
    setPublishing(true);
    try {
      await apiFetch("/api/v1/guide/templates", {
        method: "POST",
        body: JSON.stringify({
          province_code: provinceCode.trim(),
          title: tplTitle.trim(),
          description: tplDesc.trim() || null,
          stops: templateStops.map((stop) => ({ ...stop, day_number: Number(stop.day_number) })),
          is_published: true,
        }),
      });
      setTplTitle("");
      setTplDesc("");
      setTemplateStops([emptyTemplateStop]);
      setShowCreateTpl(false);
      setToast("Đã xuất bản Lịch trình Thổ địa thành công.");
      await loadStudio();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi xuất bản lịch trình.");
    } finally {
      setPublishing(false);
    }
  }

  async function saveLive(shouldSwap: boolean) {
    if (savingLive) return;
    setLiveError(null);
    setToast(null);
    const nextErrors: typeof planBErrors = {
      liveItinId: validateUuid(liveItinId, "mã lịch trình"),
      planBPoiId: shouldSwap ? validateUuid(planBPoiId, "điểm thay thế") : undefined,
      pickupLabel: validateOptionalText(pickupLabel, "tên điểm đón", 200),
      meetingTime: validateTimeHHMM(meetingTime, "giờ hẹn đón"),
      details: (pickupCoords.lat || pickupCoords.lng) && !validPin ? "Nhập đủ tọa độ điểm đón tại Việt Nam."
        : !shouldSwap && (checklistLabels.length > 50 || checklistLabels.some((label) => label.length > 200)
          || new Set(checklistLabels).size !== checklistLabels.length)
          ? "Checklist tối đa 50 mục khác nhau, mỗi mục tối đa 200 ký tự."
          : !shouldSwap ? validateOptionalText(reminder, "lời nhắc lịch hẹn", 400) : undefined,
    };
    if (hasValidationErrors(nextErrors)) {
      setPlanBErrors(nextErrors);
      return;
    }
    setPlanBErrors({});
    if (!liveRecord || liveRecord.id !== liveItinId.trim()) {
      setLiveError("Chọn và tải lịch trình trước khi lưu.");
      return;
    }
    if (shouldSwap && (stopIndex === "" || !liveRecord.active_stops_json[Number(stopIndex)])) {
      setLiveError("Chọn điểm dừng cần thay.");
      return;
    }
    setSavingLive(true);
    try {
      const res = await apiFetch<LiveItinerary>(
        `/api/v1/guide/live-itineraries/${liveRecord.id}/${shouldSwap ? "plan-b" : "live-state"}`,
        {
          method: shouldSwap ? "POST" : "PATCH",
          body: JSON.stringify({
            expected_version: liveRecord.version,
            ...(validPin ? { pickup_pin_lat: lat, pickup_pin_lng: lng } : {}),
            pickup_pin_label: pickupLabel.trim(),
            meeting_time_text: meetingTime.trim(),
            ...(shouldSwap ? {
              stop_index: Number(stopIndex),
              plan_b_destination_id: planBPoiId,
              reason: "Điểm thay thế do hướng dẫn viên chọn",
            } : {
              checklist: checklistLabels.map((label) => ({ label, done: doneLabels.includes(label) })),
              meeting_reminder_text: reminder.trim(),
            }),
          }),
        }
      );
      setLiveRecord((current) => current && { ...current, ...res });
      setToast(`Đã lưu lịch trình chia sẻ phiên bản ${res.version}.`);
    } catch (err) {
      setLiveError(err instanceof ApiError && err.status === 409
        ? "Lịch trình đã thay đổi. Tải lại lịch trình trước khi lưu tiếp."
        : err instanceof ApiError ? err.message : "Không thể đồng bộ lịch trình.");
    } finally {
      setSavingLive(false);
    }
  }

  async function updateInquiry(inquiry: Inquiry, status: InquiryStatus) {
    if (updatingInquiry) return;
    setUpdatingInquiry(inquiry.id);
    setInboxError(null);
    try {
      const updated = await apiFetch<Inquiry>(
        `/api/v1/guide/micro-tour-inquiries/${encodeURIComponent(inquiry.id)}/status`,
        {
          method: "PATCH",
          body: JSON.stringify({ status, note: inquiry.guide_response_note ?? null }),
        }
      );
      setInquiries((rows) => rows?.map((row) => row.id === updated.id ? updated : row) ?? null);
    } catch (err) {
      setInboxError(err instanceof ApiError ? err.message : "Không thể cập nhật trạng thái yêu cầu.");
    } finally {
      setUpdatingInquiry(null);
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

  return (
      <div className="max-w-lg mx-auto my-12 rounded-2xl border border-tertiary-fixed-dim bg-tertiary-fixed p-8 text-center">
        <span className="material-symbols-outlined text-4xl text-tertiary">verified_user</span>
        <h1 className="mt-3 font-headline-sm text-headline-sm text-on-tertiary-fixed">
          Trang này dành cho hướng dẫn viên
        </h1>
        <p className="mt-1 text-body-md text-on-tertiary-fixed-variant">
          {user ? "Tài khoản hiện tại không phải tài khoản hướng dẫn viên." : "Đăng nhập bằng tài khoản hướng dẫn viên để tiếp tục."}
        </p>
        <Link
          href="/login"
          className="mt-4 inline-block rounded-lg bg-tertiary-container px-5 py-2.5 text-body-sm font-semibold text-on-tertiary"
        >
          {user ? "Đổi tài khoản" : "Đăng nhập"}
        </Link>
      </div>
    );
  }

  const totalClones = templates.reduce((acc, t) => acc + (t.clone_count || 0), 0);
  const minPayoutPct = summary
    ? Math.min(
        100,
        Math.round(((summary.mature_unpaid_vnd ?? 0) / (summary.min_payout_vnd || 200_000)) * 100)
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
            { id: "live", icon: "sensors", label: "Điều phối trực tiếp" },
            { id: "revenue", icon: "bar_chart", label: "Doanh thu theo nhóm" },
            { id: "inbox", icon: "inbox", label: "Yêu cầu từ khách" },
            { id: "templates", icon: "map", label: "Lịch trình của bạn" },
          ].map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setActiveNav(item.id as typeof activeNav);
                document.getElementById(`studio-${item.id}`)?.scrollIntoView({ block: "start" });
              }}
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
            <span>Đối soát hoa hồng</span>
          </div>
          <p className="font-body-sm text-on-surface-variant">
            Hoa hồng được đối soát sau 45 ngày. TripMind không thu phí khi khách liên hệ trực tiếp với bạn.
          </p>
        </div>
      </aside>

      {/* Main Dashboard Content */}
      <div id="studio-overview" className="flex-1 min-w-0 w-full scroll-mt-32 p-4 md:p-6 overflow-x-clip space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h1 className="font-headline-md text-headline-md text-on-surface">
              Hoa hồng và điều phối chuyến đi
            </h1>
            <p className="font-body-md text-body-md text-on-surface-variant mt-0.5">
              Theo dõi hoa hồng, cập nhật chuyến đi đang diễn ra và trả lời yêu cầu từ khách.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {summary && (
              <span className="px-3 py-1.5 rounded-full bg-primary-fixed text-on-primary-fixed-variant font-mono-sm font-semibold">
                {summary.is_verified_local_guide
                  ? "Thổ địa xác thực • 45%"
                  : "Hướng dẫn viên • 35%"}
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
            <h2 className="font-headline-sm text-headline-sm text-on-surface">
              Xuất bản lịch trình thổ địa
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
                    setTemplateStops([emptyTemplateStop]);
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
            </div>
            <div className="space-y-2 text-body-sm">
              {templateStops.map((stop, index) => {
                const change = (field: keyof typeof emptyTemplateStop, value: string) => {
                  setTemplateStops((prev) => prev.map((item, i) => i === index ? { ...item, [field]: value } : item));
                  setTplErrors((prev) => ({ ...prev, poiId: undefined }));
                };
                return (
                  <fieldset key={index} disabled={publishing} className="flex flex-wrap items-end gap-3 rounded-lg border border-outline-variant p-2">
                    <legend>Điểm dừng {index + 1}</legend>
                    <label className="grid flex-1 gap-1">
                      Điểm đến {index + 1}
                      <select value={stop.destination_id} onChange={(e) => change("destination_id", e.target.value)}
                        className="w-full min-w-0 rounded-lg border border-outline-variant bg-white p-2">
                        <option value="">Chọn điểm đến</option>
                        {templatePois.map((poi) => <option key={poi.destination_id} value={poi.destination_id}>{poi.canonical_name}</option>)}
                      </select>
                    </label>
                    <label className="grid gap-1">
                      Ngày của điểm {index + 1}
                      <input type="text" inputMode="numeric" value={stop.day_number} onChange={(e) => change("day_number", e.target.value)}
                        className="w-20 rounded-lg border border-outline-variant bg-white p-2" />
                    </label>
                    <label className="grid gap-1">
                      Giờ của điểm {index + 1}
                      <input type="time" value={stop.time_slot} onChange={(e) => change("time_slot", e.target.value)}
                        className="w-full min-w-0 rounded-lg border border-outline-variant bg-white p-2" />
                    </label>
                    {templateStops.length > 1 && <button type="button" className="px-2 py-2 text-error"
                      onClick={() => setTemplateStops((prev) => prev.filter((_, i) => i !== index))}>Bỏ điểm {index + 1}</button>}
                  </fieldset>
                );
              })}
              <FieldError message={tplErrors.poiId} />
              <button type="button" disabled={publishing || templateStops.length >= 30}
                onClick={() => setTemplateStops((prev) => [...prev, emptyTemplateStop])}
                className="rounded-lg border border-outline-variant px-3 py-2 text-primary">Thêm điểm dừng</button>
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
                disabled={publishing}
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
              <span className="font-body-sm text-on-surface-variant">Hoa hồng đến hạn chưa chi</span>
              <span className="material-symbols-outlined text-primary text-[18px]">
                account_balance_wallet
              </span>
            </div>
            <div className="font-mono-lg text-on-surface tabular-nums">
              {formatVnd(summary?.mature_unpaid_vnd)}
            </div>
            {summary && (
              <dl className="mt-2 grid grid-cols-2 gap-1 text-body-sm">
                <dt>Dự kiến từ lượt nhấp</dt><dd>{formatVnd(summary.estimated_click_commission_vnd)}</dd>
                <dt>Đã xác nhận, chờ đến hạn</dt><dd>{formatVnd(summary.pending_maturity_vnd)}</dd>
                <dt>Đã chi</dt><dd>{formatVnd(summary.paid_out_vnd)}</dd>
              </dl>
            )}
            <div className="mt-3">
              <div className="flex items-center justify-between font-mono-sm text-on-surface-variant mb-1.5">
                <span>Ngưỡng chi {formatVnd(summary?.min_payout_vnd ?? 200_000)}</span>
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
              {summary?.share_rate_pct ?? 35}% hoa hồng thực nhận
            </div>
            <div className="mt-3">
              <span className="px-2.5 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed font-mono-sm">
                {summary?.is_verified_local_guide ? "Thổ địa xác thực" : "Hướng dẫn viên"}
              </span>
            </div>
          </div>

          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2 mb-3">
              <span className="font-body-sm text-on-surface-variant">
                Lượt nhấp hợp lệ
              </span>
              <span className="material-symbols-outlined text-primary text-[18px]">ads_click</span>
            </div>
            <div className="font-mono-lg text-on-surface tabular-nums">
              {summary?.total_valid_clicks ?? 0} lượt
            </div>
            <div className="mt-3">
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-secondary-fixed text-on-secondary-fixed font-mono-sm">
                <span className="material-symbols-outlined text-[13px]">check_circle</span>
                {summary?.total_blocked_self_clicks ?? 0} lượt tự nhấp đã loại
              </span>
            </div>
          </div>

          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2 mb-3">
              <span className="font-body-sm text-on-surface-variant">
                Lượt nhân bản lịch trình
              </span>
              <span className="material-symbols-outlined text-primary text-[18px]">
                content_copy
              </span>
            </div>
            <div className="font-mono-lg text-on-surface tabular-nums">{totalClones} lượt</div>
            <div className="mt-3 font-body-sm text-on-surface-variant">
              Trên {publishedTemplates.length} lịch trình đã xuất bản
            </div>
          </div>
        </section>

        {/* 2. Live Itinerary Control Room Card */}
        <section id="studio-live" className="scroll-mt-32 bg-surface-container-lowest border border-outline-variant rounded-xl p-5">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-5 border-b border-outline-variant">
            <div className="flex items-center gap-3">
              <span className="w-2.5 h-2.5 rounded-full bg-tertiary-container animate-pulse shrink-0" />
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="font-headline-sm text-headline-sm text-on-surface">Điều phối chuyến đi trực tiếp</h2>
                  <span className="px-2.5 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed font-mono-sm">
                    Cập nhật tức thì
                  </span>
                </div>
                <p className="font-body-md text-on-surface-variant mt-0.5">
                  Đổi điểm dừng, đặt điểm đón và giờ hẹn. Khách thấy ngay trên liên kết chia sẻ.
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

          {liveError && <p role="alert" className="mt-3 text-body-sm text-error">{liveError}</p>}
          <form noValidate onSubmit={(event) => { event.preventDefault(); void saveLive(true); }}
            className="grid grid-cols-1 lg:grid-cols-12 gap-6 pt-4">
            <div className="lg:col-span-7 space-y-3">
              <label className="grid gap-1 text-body-sm font-semibold">
                Lịch trình đang chia sẻ
                <select value={liveChoices.some((choice) => choice.id === liveItinId) ? liveItinId : ""}
                  disabled={savingLive} onChange={(event) => setLiveItinId(event.target.value)}
                  className="w-full min-w-0 rounded-lg border border-outline-variant bg-white p-2">
                  <option value="">Chọn lịch trình</option>
                  {liveChoices.map((choice) => <option key={choice.id} value={choice.id}>{choice.title}</option>)}
                </select>
              </label>
              <div>
                <label className="block font-body-sm font-semibold text-on-surface mb-1">
                  Hoặc dán mã lịch trình khách gửi
                </label>
                <input
                  type="text"
                  aria-label="Mã lịch trình"
                  value={liveItinId}
                  disabled={savingLive}
                  onChange={(e) => {
                    setLiveItinId(e.target.value);
                    if (planBErrors.liveItinId) {
                      setPlanBErrors((prev) => ({ ...prev, liveItinId: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(planBErrors.liveItinId)}
                  placeholder="Mã lịch trình..."
                  className={`w-full h-10 px-3 rounded-lg border bg-surface font-mono-sm ${
                    planBErrors.liveItinId ? "border-error" : "border-outline-variant"
                  }`}
                />
                <FieldError message={planBErrors.liveItinId} className="mt-1 text-xs font-medium text-error" />
              </div>
              {liveRecord && (
                <>
                  <div className="flex flex-wrap items-center gap-3 text-body-sm">
                    <span>{liveRecord.title} · v{liveRecord.version}</span>
                    <button type="button" disabled={savingLive} onClick={() => setLiveReload((value) => value + 1)}
                      className="text-primary underline">Tải lại lịch trình</button>
                  </div>
                  <label className="grid gap-1 text-body-sm font-semibold">
                    Điểm dừng cần thay
                    <select value={stopIndex} disabled={savingLive} onChange={(event) => setStopIndex(event.target.value)}
                      className="w-full min-w-0 rounded-lg border border-outline-variant bg-white p-2">
                      <option value="">Chọn điểm dừng</option>
                      {(liveRecord.active_stops_json ?? []).map((stop, index) => (
                        <option key={index} value={index}>{index + 1}. {stop.canonical_name}</option>
                      ))}
                    </select>
                  </label>
                </>
              )}
              <div>
                <label className="block font-body-sm font-semibold text-on-surface mb-1">
                  Điểm thay thế
                </label>
                <select
                  aria-label="Điểm thay thế"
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
                      {p.canonical_name} ({provinces.find((unit) => unit.unit_code === p.province_code)?.name ?? p.province_code})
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
                  aria-label="Tên điểm đón"
                  value={pickupLabel}
                  onChange={(e) => {
                    setPickupLabel(e.target.value);
                    if (planBErrors.pickupLabel) {
                      setPlanBErrors((prev) => ({ ...prev, pickupLabel: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(planBErrors.pickupLabel)}
                  placeholder="Tên điểm đón, ví dụ: Sảnh chính"
                  className={`w-full h-10 px-3 rounded-lg bg-white border font-mono-sm ${
                    planBErrors.pickupLabel ? "border-error" : "border-outline-variant"
                  }`}
                />
                <FieldError message={planBErrors.pickupLabel} className="mt-1 text-xs font-medium text-error" />
              </div>
              <div className="grid grid-cols-2 gap-2 text-body-sm">
                {([["lat", "Vĩ độ điểm đón"], ["lng", "Kinh độ điểm đón"]] as const).map(([field, label]) => (
                  <label key={field} className="grid gap-1">
                    {label}
                    <input type="text" inputMode="decimal" value={pickupCoords[field]}
                      onChange={(event) => setPickupCoords({ ...pickupCoords, [field]: event.target.value })}
                      className="w-full rounded-lg border border-outline-variant bg-white p-2" />
                  </label>
                ))}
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
                    disabled={savingLive}
                    className="flex-1 h-10 px-4 rounded-lg bg-tertiary-container hover:bg-tertiary text-on-tertiary text-body-sm font-semibold"
                  >
                    Đổi điểm và báo khách
                  </button>
                </div>
                <FieldError message={planBErrors.meetingTime} className="text-xs font-medium text-error" />
              </div>
              {liveRecord && (
                <div className="space-y-2 text-body-sm">
                  <label className="grid gap-1">
                    Danh sách chuẩn bị
                    <textarea rows={2} value={checklistText} onChange={(event) => setChecklistText(event.target.value)}
                      placeholder="Mỗi mục một dòng" className="w-full min-w-0 rounded-lg border border-outline-variant bg-white p-2" />
                  </label>
                  {[...new Set(checklistLabels)].map((label) => (
                    <label key={label} className="flex items-center gap-2">
                      <input type="checkbox" checked={doneLabels.includes(label)} onChange={(event) => {
                        const checked = event.target.checked;
                        setDoneLabels((prev) => checked ? [...prev, label] : prev.filter((value) => value !== label));
                      }} />
                      {label}
                    </label>
                  ))}
                  <label className="grid gap-1">
                    Nhắc lịch hẹn
                    <input value={reminder} onChange={(event) => setReminder(event.target.value)}
                      className="w-full min-w-0 rounded-lg border border-outline-variant bg-white p-2" />
                  </label>
                  <button type="button" disabled={savingLive} onClick={() => void saveLive(false)}
                    className="rounded-lg bg-primary px-3 py-2 text-on-primary">Lưu điểm hẹn và danh sách chuẩn bị</button>
                </div>
              )}
              <FieldError message={planBErrors.details} />
            </div>
          </form>
        </section>

        {/* 3. Bottom 2-Column Split: 4-Group Affiliate Table + Micro-tour Non-OTA */}
        <section className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          <div id="studio-revenue" className="scroll-mt-32 xl:col-span-7 bg-surface-container-lowest border border-outline-variant rounded-xl p-5">
            <h2 className="font-headline-sm text-headline-sm text-on-surface">
              Doanh thu theo nhóm dịch vụ
            </h2>
            <p className="font-body-sm text-on-surface-variant mt-0.5 mb-4">
              Tính cho lượt nhấp cuối trong 7 ngày, đối soát theo chu kỳ {summary?.settlement_cycle || "T+45"}
            </p>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-outline-variant font-body-sm text-on-surface-variant">
                    <th className="py-3 pr-4 font-medium">Nhóm dịch vụ</th>
                    <th className="py-3 px-3 text-right font-medium">Nhấp hợp lệ</th>
                    <th className="py-3 px-3 text-right font-medium">Tự nhấp bị loại</th>
                    <th className="py-3 px-3 text-right font-medium">Hoa hồng ròng</th>
                    <th className="py-3 pl-3 text-right font-medium">Phần của bạn</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant font-body-md">
                  {(summary?.by_service_group || []).length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-6 text-center text-on-surface-variant">
                        Chưa có lượt nhấp liên kết đối tác.
                      </td>
                    </tr>
                  ) : (
                    summary?.by_service_group.map((g) => (
                      <tr key={g.service_group} className="h-12">
                        <td className="py-3 pr-4 font-mono-md font-semibold text-on-surface">
                          {SERVICE_LABELS[g.service_group] ?? g.service_group}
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

          <div className="xl:col-span-5 space-y-4 rounded-xl border border-outline-variant bg-surface-container-lowest p-5">
            <section id="studio-inbox" aria-label="Hộp thư yêu cầu từ du khách" className="scroll-mt-32 space-y-2">
              <h2 className="font-headline-sm text-headline-sm">Yêu cầu từ du khách</h2>
              {inboxError && (
                <div role="alert" className="flex items-center justify-between gap-2 text-body-sm text-error">
                  <p>{inboxError}</p>
                  <button type="button" className="underline" onClick={() => void loadInbox()}>Tải lại</button>
                </div>
              )}
              {inquiries?.length === 0 && <p className="text-body-sm text-on-surface-variant">Chưa có yêu cầu.</p>}
              {inquiries?.map((inquiry) => (
                <article key={inquiry.id} className="space-y-2 rounded-lg border border-outline-variant p-3 text-body-sm">
                  <p className="font-semibold">{inquiry.message}</p>
                  <p>{formatDate(inquiry.preferred_date)} • {inquiry.group_size} khách • <span>{inquiryLabels[inquiry.status]}</span></p>
                  {(inquiry.status === "PENDING" || inquiry.status === "CONTACTED") && (
                    <div className="flex flex-wrap gap-2">
                      {(inquiry.status === "PENDING"
                        ? [["CONTACTED", "Đánh dấu đã liên hệ"], ["ACCEPTED", "Chấp nhận"], ["DECLINED", "Từ chối"]] as const
                        : [["ACCEPTED", "Chấp nhận"], ["DECLINED", "Từ chối"]] as const
                      ).map(([status, label]) => (
                        <button key={status} type="button" disabled={Boolean(updatingInquiry)}
                          className="rounded border border-outline-variant px-2 py-1 text-primary"
                          onClick={() => void updateInquiry(inquiry, status)}>{label}</button>
                      ))}
                    </div>
                  )}
                </article>
              ))}
            </section>
            <section id="studio-templates" className="scroll-mt-32 space-y-2">
              <h3 className="text-body-sm font-semibold">Lịch trình đã xuất bản ({publishedTemplates.length})</h3>
              {publishedTemplates.map((template) => (
                <div key={template.id} className="flex justify-between gap-2 rounded-lg border border-outline-variant p-2 text-body-sm">
                  <span>{template.title}</span><span>{template.clone_count} lượt nhân bản</span>
                </div>
              ))}
            </section>
          </div>
        </section>
      </div>
    </div>
  );
}
