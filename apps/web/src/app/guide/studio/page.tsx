"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  BadgeCheck,
  Coins,
  PlusCircle,
  RefreshCw,
  Send,
  ShieldAlert,
} from "lucide-react";
import {
  AdminUnitItem,
  ApiError,
  apiFetch,
  DestinationItem,
  formatVnd,
} from "@/lib/api";
import { isGuideRole, useAuth } from "@/lib/auth";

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

  // Publish template form
  const [provinceCode, setProvinceCode] = useState("48");
  const [tplTitle, setTplTitle] = useState("");
  const [tplDesc, setTplDesc] = useState("");
  const [selectedPoiId, setSelectedPoiId] = useState("");
  const [tplStatus, setTplStatus] = useState<string | null>(null);

  // Live Itinerary Plan B push
  const [liveItinId, setLiveItinId] = useState("");
  const [planBPoiId, setPlanBPoiId] = useState("");
  const [pickupLabel, setPickupLabel] = useState("Cổng chính — Điểm tập trung");
  const [meetingTime, setMeetingTime] = useState("08:30 sáng");
  const [liveStatus, setLiveStatus] = useState<string | null>(null);

  // Micro-tour Non-OTA inquiry test
  const [inqProvince, setInqProvince] = useState("48");
  const [inqDate, setInqDate] = useState("2026-12-25");
  const [inqMsg, setInqMsg] = useState("Cần HDV bản địa dẫn 4 người tham quan nửa ngày.");
  const [inqStatus, setInqStatus] = useState<string | null>(null);

  const [error, setError] = useState<string | null>(null);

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

  async function handlePublishTemplate(e: FormEvent) {
    e.preventDefault();
    setTplStatus(null);
    setError(null);
    if (!selectedPoiId) return;
    try {
      await apiFetch("/api/v1/guide/templates", {
        method: "POST",
        body: JSON.stringify({
          province_code: provinceCode,
          title: tplTitle,
          description: tplDesc || null,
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
      setTplStatus("Đã xuất bản Lịch trình Thổ địa thành công.");
      await loadStudio();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi xuất bản lịch trình.");
    }
  }

  async function handlePushLivePlanB(e: FormEvent) {
    e.preventDefault();
    setLiveStatus(null);
    setError(null);
    try {
      const res = await apiFetch<{ version: number }>(
        `/api/v1/guide/live-itineraries/${liveItinId}/plan-b`,
        {
          method: "POST",
          body: JSON.stringify({
            stop_index: 0,
            plan_b_destination_id: planBPoiId,
            reason: "Cập nhật Plan B từ Guide Studio",
            pickup_pin_lat: 16.0611,
            pickup_pin_lng: 108.2278,
            pickup_pin_label: pickupLabel,
            meeting_time_text: meetingTime,
          }),
        }
      );
      setLiveStatus(`Đã đồng bộ Live Itinerary lên v${res.version}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi đồng bộ Live Itinerary.");
    }
  }

  async function handleMicroTourInquiry(e: FormEvent) {
    e.preventDefault();
    setInqStatus(null);
    setError(null);
    if (!user?.id) return;
    try {
      const res = await apiFetch<{ non_ota_notice: string }>(
        "/api/v1/guide/micro-tour-inquiries",
        {
          method: "POST",
          body: JSON.stringify({
            guide_user_id: user.id,
            province_code: inqProvince,
            preferred_date: inqDate,
            group_size: 4,
            message: inqMsg,
          }),
        }
      );
      setInqStatus(res.non_ota_notice);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Lỗi gửi yêu cầu Micro-tour.");
    }
  }

  if (!authLoading && (!user || !isGuideRole(user.role))) {
    return (
      <div className="mx-auto max-w-lg rounded-2xl border border-amber-200 bg-amber-50 p-8 text-center">
        <ShieldAlert className="mx-auto h-8 w-8 text-amber-600" />
        <h1 className="mt-3 text-xl font-bold text-amber-950">Yêu cầu quyền TOUR_GUIDE</h1>
        <p className="mt-1 text-sm text-amber-800">
          Vui lòng đăng nhập bằng tài khoản Hướng dẫn viên (`TOUR_GUIDE`) để mở Guide Studio.
        </p>
        <Link
          href="/login"
          className="mt-4 inline-block rounded-lg bg-brand-primary px-4 py-2 text-sm font-semibold text-white"
        >
          Đăng nhập
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand-ink">
            Tour Guide Studio & Hoa hồng Affiliate
          </h1>
          <p className="text-sm text-slate-600">
            Xuất bản Lịch trình Thổ địa, điều phối Live Plan B và đối soát hoa hồng OQ-024 (35% / 45%).
          </p>
        </div>

        {summary && (
          <div className="flex items-center gap-2 rounded-xl border border-sky-200 bg-sky-50 px-4 py-2 text-xs font-semibold text-brand-deep">
            <BadgeCheck className="h-4 w-4 text-brand-primary" />
            <span>
              {summary.is_verified_local_guide ? "Thổ địa xác thực (45%)" : "HDV Thường (35%)"}
            </span>
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Commission KPI Cards */}
      {summary && (
        <section className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-brand-border bg-white p-4">
              <p className="text-xs text-slate-500">Tổng hoa hồng HDV ({summary.share_rate_pct}%)</p>
              <p className="font-mono-code mt-1 text-2xl font-bold text-brand-deep">
                {formatVnd(summary.total_guide_share_vnd)}
              </p>
              <p className="mt-1 text-[11px] text-slate-500">{summary.settlement_cycle}</p>
            </div>
            <div className="rounded-xl border border-brand-border bg-white p-4">
              <p className="text-xs text-slate-500">Click hợp lệ (7d Last-Click)</p>
              <p className="font-mono-code mt-1 text-2xl font-bold text-emerald-700">
                {summary.total_valid_clicks}
              </p>
            </div>
            <div className="rounded-xl border border-brand-border bg-white p-4">
              <p className="text-xs text-slate-500">Self-Click bị chặn (100%)</p>
              <p className="font-mono-code mt-1 text-2xl font-bold text-red-600">
                {summary.total_blocked_self_clicks}
              </p>
            </div>
            <div className="rounded-xl border border-brand-border bg-white p-4">
              <p className="text-xs text-slate-500">Ngưỡng rút tối thiểu</p>
              <p className="font-mono-code mt-1 text-lg font-bold text-brand-ink">
                {formatVnd(summary.min_payout_vnd)}
              </p>
              <p className="mt-1 text-xs font-semibold text-brand-primary">
                {summary.payout_eligible ? "Đủ điều kiện rút" : "Chưa đạt ngưỡng"}
              </p>
            </div>
          </div>

          <div className="rounded-xl border border-brand-border bg-white p-4">
            <h2 className="flex items-center gap-2 text-sm font-bold text-brand-ink">
              <Coins className="h-4 w-4 text-brand-accent" />
              Phân bổ theo 4 nhóm dịch vụ Affiliate
            </h2>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-brand-border text-slate-500">
                  <tr>
                    <th className="py-2">Nhóm</th>
                    <th className="py-2">Click hợp lệ</th>
                    <th className="py-2">Self-Click chặn</th>
                    <th className="py-2">Net Commission</th>
                    <th className="py-2">Phần HDV</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.by_service_group.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-4 text-center text-slate-500">
                        Chưa phát sinh click affiliate.
                      </td>
                    </tr>
                  ) : (
                    summary.by_service_group.map((g) => (
                      <tr key={g.service_group} className="border-b border-brand-border/60">
                        <td className="font-mono-code py-2 font-bold">{g.service_group}</td>
                        <td className="font-mono-code py-2">{g.valid_clicks}</td>
                        <td className="font-mono-code py-2 text-red-600">{g.blocked_self_clicks}</td>
                        <td className="font-mono-code py-2">{formatVnd(g.net_commission_vnd)}</td>
                        <td className="font-mono-code py-2 font-bold text-emerald-700">
                          {formatVnd(g.guide_share_vnd)}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {/* Publish Template + Live Plan B */}
      <div className="grid gap-5 lg:grid-cols-2">
        <form
          onSubmit={handlePublishTemplate}
          className="space-y-3 rounded-xl border border-brand-border bg-white p-5 shadow-sm"
        >
          <h2 className="flex items-center gap-2 text-base font-bold text-brand-ink">
            <PlusCircle className="h-4 w-4 text-brand-primary" />
            Xuất bản Lịch trình Thổ địa (100% Gold POI)
          </h2>
          <input
            type="text"
            required
            value={tplTitle}
            onChange={(e) => setTplTitle(e.target.value)}
            placeholder="Tên lịch trình (VD: Food Tour & Cầu Rồng Đà Nẵng)"
            className="w-full rounded-lg border border-brand-border px-3 py-2 text-sm"
          />
          <div className="grid gap-2 sm:grid-cols-2">
            <select
              value={provinceCode}
              onChange={(e) => setProvinceCode(e.target.value)}
              className="rounded-lg border border-brand-border px-3 py-2 text-sm"
            >
              {provinces.map((p) => (
                <option key={p.id} value={p.unit_code}>
                  {p.unit_code} — {p.name}
                </option>
              ))}
            </select>
            <select
              value={selectedPoiId}
              onChange={(e) => setSelectedPoiId(e.target.value)}
              className="rounded-lg border border-brand-border px-3 py-2 text-sm"
            >
              {pois.map((poi) => (
                <option key={poi.destination_id} value={poi.destination_id}>
                  {poi.canonical_name} ({poi.province_code})
                </option>
              ))}
            </select>
          </div>
          <textarea
            value={tplDesc}
            onChange={(e) => setTplDesc(e.target.value)}
            rows={2}
            placeholder="Mô tả kinh nghiệm bản địa..."
            className="w-full rounded-lg border border-brand-border px-3 py-2 text-sm"
          />
          <div className="flex items-center justify-between">
            <span className="text-xs text-emerald-700">{tplStatus}</span>
            <button
              type="submit"
              className="rounded-lg bg-brand-accent px-4 py-2 text-sm font-semibold text-white hover:bg-orange-700"
            >
              Xuất bản
            </button>
          </div>
        </form>

        <div className="space-y-4">
          <form
            onSubmit={handlePushLivePlanB}
            className="space-y-3 rounded-xl border border-brand-border bg-white p-5 shadow-sm"
          >
            <h2 className="flex items-center gap-2 text-base font-bold text-brand-ink">
              <RefreshCw className="h-4 w-4 text-brand-primary" />
              Điều phối Live Itinerary Plan B & Ghim cổng đón
            </h2>
            <input
              type="text"
              required
              value={liveItinId}
              onChange={(e) => setLiveItinId(e.target.value)}
              placeholder="UUID Live Itinerary (từ bản clone của khách)"
              className="font-mono-code w-full rounded-lg border border-brand-border px-3 py-2 text-xs"
            />
            <select
              value={planBPoiId}
              onChange={(e) => setPlanBPoiId(e.target.value)}
              className="w-full rounded-lg border border-brand-border px-3 py-2 text-sm"
            >
              {pois.map((poi) => (
                <option key={poi.destination_id} value={poi.destination_id}>
                  Plan B: {poi.canonical_name}
                </option>
              ))}
            </select>
            <div className="grid gap-2 sm:grid-cols-2">
              <input
                type="text"
                value={pickupLabel}
                onChange={(e) => setPickupLabel(e.target.value)}
                placeholder="Ghim cổng đón"
                className="rounded-lg border border-brand-border px-3 py-2 text-xs"
              />
              <input
                type="text"
                value={meetingTime}
                onChange={(e) => setMeetingTime(e.target.value)}
                placeholder="Giờ tập trung"
                className="rounded-lg border border-brand-border px-3 py-2 text-xs"
              />
            </div>
            <div className="flex items-center justify-between">
              <span className="text-xs text-emerald-700">{liveStatus}</span>
              <button
                type="submit"
                className="rounded-lg bg-brand-primary px-4 py-2 text-xs font-semibold text-white"
              >
                Đẩy cập nhật Live
              </button>
            </div>
          </form>

          <form
            onSubmit={handleMicroTourInquiry}
            className="space-y-2 rounded-xl border border-brand-border bg-white p-4 shadow-sm"
          >
            <h3 className="flex items-center gap-1.5 text-sm font-bold text-brand-ink">
              <Send className="h-4 w-4 text-brand-accent" />
              Micro-tour Inquiry (Non-OTA)
            </h3>
            <div className="grid gap-2 sm:grid-cols-2">
              <input
                type="text"
                value={inqProvince}
                onChange={(e) => setInqProvince(e.target.value)}
                className="rounded-lg border border-brand-border px-3 py-1.5 text-xs"
              />
              <input
                type="date"
                value={inqDate}
                onChange={(e) => setInqDate(e.target.value)}
                className="rounded-lg border border-brand-border px-3 py-1.5 text-xs"
              />
            </div>
            <input
              type="text"
              value={inqMsg}
              onChange={(e) => setInqMsg(e.target.value)}
              className="w-full rounded-lg border border-brand-border px-3 py-1.5 text-xs"
            />
            <div className="flex items-center justify-between">
              <span className="text-xs text-emerald-700">{inqStatus}</span>
              <button
                type="submit"
                className="rounded-lg border border-brand-border bg-brand-subtle px-3 py-1.5 text-xs font-semibold"
              >
                Gửi liên hệ mẫu
              </button>
            </div>
          </form>
        </div>
      </div>

      {/* Published Templates */}
      <section className="rounded-xl border border-brand-border bg-white p-5">
        <h2 className="text-base font-bold text-brand-ink">
          Lịch trình Thổ địa đã xuất bản ({templates.length})
        </h2>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {templates.map((t) => (
            <div key={t.id} className="rounded-lg border border-brand-border bg-brand-subtle p-3 text-xs">
              <div className="font-bold text-brand-ink">{t.title}</div>
              <div className="mt-1 text-slate-500">
                Tỉnh {t.province_code} • {t.clone_count} lượt clone
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
