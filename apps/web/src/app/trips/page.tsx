"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { ApiError, apiFetch, formatDate, formatTransportMode, removeOfflineTrip } from "@/lib/api";
import { PlacePhoto } from "@/components/PlacePhoto";
import { PROVINCE_PHOTOS } from "@/lib/placePhotos";
import { isGuideRole, useAuth } from "@/lib/auth";
import { Footer } from "@/components/Footer";
import { FieldError } from "@/components/FieldError";
import { GuideInquiryForm } from "@/components/GuideInquiryForm";
import { LivePartnerLinks } from "@/components/LivePartnerLinks";
import {
  FieldErrors,
  hasValidationErrors,
  validateDateRange,
  validateOneOf,
  validateRequiredText,
} from "@/lib/validation";

type CreateTripField = "title" | "startDate" | "endDate" | "mode";

interface TripRow {
  id: string;
  title: string;
  start_date: string;
  end_date: string;
  transport_mode: string;
  stop_count: number;
  active_share_count: number;
  cover_province_code?: string | null;
}

interface GuideTemplateRow {
  id: string;
  creator_guide_id: string;
  creator_name: string;
  is_verified_local_guide: boolean;
  province_code: string;
  title: string;
  description: string | null;
  clone_count: number;
  stops_json: unknown[];
}

/** Local calendar date; toISOString would give yesterday during a Vietnamese morning. */
function dateFromToday(days: number) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}

export default function TripsPage() {
  const router = useRouter();
  const { token, user, loading: authLoading } = useAuth();
  const [trips, setTrips] = useState<TripRow[]>([]);
  const [templates, setTemplates] = useState<GuideTemplateRow[]>([]);
  const [filterTab, setFilterTab] = useState<
    "all" | "CAR" | "MOTORCYCLE" | "WALKING"
  >("all");
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [contactTemplateId, setContactTemplateId] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [mode, setMode] = useState<"CAR" | "MOTORCYCLE" | "WALKING">("CAR");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors<CreateTripField>>(
    {},
  );
  const [clonedNotice, setClonedNotice] = useState<{
    title: string;
    tripId?: string;
    shareUrl: string;
    liveId?: string;
    destinationId?: string;
  } | null>(null);

  const loadData = useCallback(async () => {
    try {
      const tplRes = await apiFetch<{ items: GuideTemplateRow[] }>(
        "/api/v1/guide/templates",
      );
      setTemplates(tplRes.items || []);
    } catch {
      // ignore
    }
    if (!token) return;
    try {
      const tripRes = await apiFetch<{ items: TripRow[] }>("/api/v1/trips");
      setTrips(tripRes.items || []);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Không thể tải danh sách chuyến đi.",
      );
    }
  }, [token]);

  useEffect(() => {
    if (!authLoading) {
      void loadData().then(() => {
        // The lists above this section push it down after the browser has already jumped to the hash.
        if (window.location.hash === "#guide-templates") {
          requestAnimationFrame(() => document.getElementById("guide-templates")?.scrollIntoView());
        }
      });
    }
  }, [authLoading, loadData]);

  async function handleCreateTrip(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!token) {
      router.push("/login");
      return;
    }
    const dateErrors = validateDateRange(startDate, endDate);
    const nextErrors: FieldErrors<CreateTripField> = {
      title: validateRequiredText(title, "tên tuyến đi", { min: 2, max: 200 }),
      startDate: dateErrors.startDate,
      endDate: dateErrors.endDate,
      mode: validateOneOf(
        mode,
        ["CAR", "MOTORCYCLE", "WALKING"],
        "phương tiện",
      ),
    };
    if (hasValidationErrors(nextErrors)) {
      setFieldErrors(nextErrors);
      return;
    }
    setFieldErrors({});
    setCreating(true);
    try {
      const created = await apiFetch<{ id: string }>("/api/v1/trips", {
        method: "POST",
        body: JSON.stringify({
          title: title.trim(),
          start_date: startDate.trim(),
          end_date: endDate.trim(),
          transport_mode: mode,
        }),
      });
      setTitle("");
      setShowCreateModal(false);
      router.push(`/trips/${created.id}`);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Không thể tạo chuyến đi.",
      );
    } finally {
      setCreating(false);
    }
  }

  async function handleDeleteTrip(id: string, title: string) {
    if (!window.confirm(`Xóa tuyến đi "${title}"? Bạn không thể hoàn tác.`)) return;
    try {
      await apiFetch(`/api/v1/trips/${id}`, { method: "DELETE" });
      removeOfflineTrip(id);
      setTrips((prev) => prev.filter((t) => t.id !== id));
      setToast("Đã xóa tuyến đi.");
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Không thể xóa chuyến đi.",
      );
    }
  }

  async function handleQuickShare(id: string) {
    try {
      const res = await apiFetch<{ share_url: string }>(
        `/api/v1/trips/${id}/share`,
        {
          method: "POST",
          body: JSON.stringify({ expires_in_hours: 168 }),
        },
      );
      setToast(`Đã tạo ShareLink: ${res.share_url}`);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Không thể tạo ShareLink.",
      );
    }
  }

  async function handleCloneTemplate(tplId: string) {
    setError(null);
    setToast(null);
    setClonedNotice(null);
    if (!token) {
      router.push("/login");
      return;
    }
    try {
      const res = await apiFetch<{
        id?: string;
        share_token: string;
        share_url?: string;
        title: string;
        trip_id?: string;
        active_stops_json?: { destination_id: string }[];
      }>(`/api/v1/guide/templates/${tplId}/clone`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      setClonedNotice({
        title: res.title,
        tripId: res.trip_id,
        shareUrl: res.share_url ?? `/shared/${encodeURIComponent(res.share_token)}`,
        liveId: res.id,
        destinationId: res.active_stops_json?.[0]?.destination_id,
      });
      await loadData();
      if (typeof window !== "undefined") {
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Không thể nhân bản lịch trình.",
      );
    }
  }

  const visibleTrips =
    filterTab === "all"
      ? trips
      : trips.filter((t) => t.transport_mode === filterTab);

  return (
    <>
      <div className="flex-1 w-full mx-auto px-4 md:px-8 py-8 md:py-10 max-w-7xl space-y-6">
        {/* 1. Page Header Row */}
        <section className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="space-y-1.5">
            <h1 className="text-headline-lg font-headline-lg text-on-surface">
              Tuyến đi của tôi
            </h1>
            <p className="text-body-lg font-body-lg text-on-surface-variant">
              Quản lý tuyến đi tự tạo, bản nháp AI và lịch trình đã nhân bản từ
              Thổ địa
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Link
              href="/explore"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg border border-outline-variant bg-surface-container-lowest text-on-surface text-body-md font-body-md font-medium hover:bg-surface-container-low hover:border-primary-container transition-colors duration-150"
            >
              <span className="material-symbols-outlined text-[18px] text-primary-container">
                auto_awesome
              </span>
              <span>Nhờ AI lập lịch trình</span>
            </Link>
            <button
              type="button"
              onClick={() => {
                if (!token) {
                  router.push("/login");
                } else {
                  setFieldErrors({});
                  if (!startDate && !endDate) {
                    setStartDate(dateFromToday(0));
                    setEndDate(dateFromToday(2));
                  }
                  setShowCreateModal((v) => !v);
                }
              }}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-tertiary-container text-on-tertiary text-body-md font-body-md font-semibold hover:bg-tertiary transition-colors duration-150"
            >
              <span>+ Tạo tuyến đi mới</span>
            </button>
          </div>
        </section>

        {error && (
          <div className="rounded-xl border border-error bg-error-container p-3.5 text-body-md text-on-error-container">
            {error}
          </div>
        )}
        {toast && (
          <div className="rounded-xl border border-primary-fixed-dim bg-primary-fixed p-3.5 text-body-md font-medium text-on-primary-fixed-variant">
            {toast}
          </div>
        )}
        {clonedNotice && (
          <div className="rounded-xl border border-primary-fixed-dim bg-primary-fixed p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-body-md text-on-primary-fixed-variant">
            <div>
              <span className="font-semibold">
                Đã nhận lịch trình &ldquo;{clonedNotice.title}&rdquo; vào Tuyến
                đi của tôi.
              </span>
              {clonedNotice.liveId && clonedNotice.destinationId && (
                <LivePartnerLinks itineraryId={clonedNotice.liveId} destinationId={clonedNotice.destinationId} />
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {clonedNotice.tripId && (
                <Link
                  href={`/trips/${clonedNotice.tripId}`}
                  className="px-3.5 py-1.5 rounded-lg bg-primary text-on-primary text-body-sm font-semibold hover:bg-on-primary-fixed-variant"
                >
                  Mở &amp; chỉnh sửa tuyến
                </Link>
              )}
              <Link
                href={clonedNotice.shareUrl}
                className="px-3.5 py-1.5 rounded-lg border border-primary bg-surface-container-lowest text-primary text-body-sm font-semibold hover:bg-surface-container-low"
              >
                Xem bản trực tiếp
              </Link>
            </div>
          </div>
        )}

        {!token && !authLoading && (
          <div className="rounded-xl border border-primary-fixed-dim bg-primary-fixed/60 p-4 text-body-md text-on-primary-fixed-variant">
            Bạn chưa đăng nhập.{" "}
            <Link href="/login" className="font-bold underline">
              Đăng nhập ngay
            </Link>{" "}
            để tạo và quản lý các chuyến đi cá nhân.
          </div>
        )}

        {/* Create Trip Inline Card */}
        {showCreateModal && (
          <form
            noValidate
            onSubmit={handleCreateTrip}
            className="bg-surface-container-lowest border border-primary-container rounded-xl p-5 space-y-4 shadow-sm"
          >
            <h2 className="text-headline-sm font-headline-sm text-on-surface">
              Khởi tạo tuyến đi mới
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-start">
              <div className="lg:col-span-2">
                <input
                  type="text"
                  aria-label="Tên tuyến đi"
                  value={title}
                  onChange={(e) => {
                    setTitle(e.target.value);
                    if (fieldErrors.title)
                      setFieldErrors((prev) => ({ ...prev, title: undefined }));
                  }}
                  aria-invalid={Boolean(fieldErrors.title)}
                  aria-describedby={
                    fieldErrors.title ? "trip-title-error" : undefined
                  }
                  placeholder="VD: Đà Nẵng – Hội An 3 ngày tự túc"
                  className={`w-full h-10 px-3 rounded-lg border bg-surface-container-lowest text-body-md ${
                    fieldErrors.title
                      ? "border-error"
                      : "border-outline-variant"
                  }`}
                />
                <FieldError
                  id="trip-title-error"
                  message={fieldErrors.title}
                  className="mt-1 text-xs font-medium text-error"
                />
              </div>
              <div>
                <input
                  type="date"
                  aria-label="Ngày bắt đầu"
                  value={startDate}
                  onChange={(e) => {
                    setStartDate(e.target.value);
                    if (fieldErrors.startDate || fieldErrors.endDate) {
                      setFieldErrors((prev) => ({
                        ...prev,
                        startDate: undefined,
                        endDate: undefined,
                      }));
                    }
                  }}
                  aria-invalid={Boolean(fieldErrors.startDate)}
                  aria-describedby={
                    fieldErrors.startDate ? "trip-start-error" : undefined
                  }
                  className={`w-full h-10 px-3 rounded-lg border bg-surface-container-lowest text-body-md ${
                    fieldErrors.startDate
                      ? "border-error"
                      : "border-outline-variant"
                  }`}
                />
                <FieldError
                  id="trip-start-error"
                  message={fieldErrors.startDate}
                  className="mt-1 text-xs font-medium text-error"
                />
              </div>
              <div>
                <input
                  type="date"
                  aria-label="Ngày kết thúc"
                  value={endDate}
                  onChange={(e) => {
                    setEndDate(e.target.value);
                    if (fieldErrors.endDate)
                      setFieldErrors((prev) => ({
                        ...prev,
                        endDate: undefined,
                      }));
                  }}
                  aria-invalid={Boolean(fieldErrors.endDate)}
                  aria-describedby={
                    fieldErrors.endDate ? "trip-end-error" : undefined
                  }
                  className={`w-full h-10 px-3 rounded-lg border bg-surface-container-lowest text-body-md ${
                    fieldErrors.endDate
                      ? "border-error"
                      : "border-outline-variant"
                  }`}
                />
                <FieldError
                  id="trip-end-error"
                  message={fieldErrors.endDate}
                  className="mt-1 text-xs font-medium text-error"
                />
              </div>
              <div>
                <div className="flex gap-2">
                  <select
                    aria-label="Phương tiện"
                    value={mode}
                    onChange={(e) => {
                      setMode(
                        e.target.value as "CAR" | "MOTORCYCLE" | "WALKING",
                      );
                      if (fieldErrors.mode)
                        setFieldErrors((prev) => ({
                          ...prev,
                          mode: undefined,
                        }));
                    }}
                    aria-invalid={Boolean(fieldErrors.mode)}
                    className="h-10 px-2.5 rounded-lg border border-outline-variant bg-surface-container-lowest text-body-sm"
                  >
                    <option value="CAR">Ô tô</option>
                    <option value="MOTORCYCLE">Xe máy</option>
                    <option value="WALKING">Đi bộ</option>
                  </select>
                  <button
                    type="submit"
                    disabled={creating}
                    className="flex-1 h-10 px-4 rounded-lg bg-tertiary-container hover:bg-tertiary text-on-tertiary text-body-sm font-semibold disabled:opacity-60"
                  >
                    {creating ? "..." : "Tạo"}
                  </button>
                </div>
                <FieldError
                  message={fieldErrors.mode}
                  className="mt-1 text-xs font-medium text-error"
                />
              </div>
            </div>
          </form>
        )}

        {/* 2. Filter Tabs Row */}
        <section className="flex flex-wrap items-center gap-2">
          {[
            { id: "all", label: `Tất cả (${trips.length})` },
            { id: "CAR", label: "Ô tô" },
            { id: "MOTORCYCLE", label: "Xe máy" },
            { id: "WALKING", label: "Đi bộ" },
          ].map((tab) => {
            const active = filterTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() =>
                  setFilterTab(
                    tab.id as "all" | "CAR" | "MOTORCYCLE" | "WALKING",
                  )
                }
                className={
                  active
                    ? "px-4 py-2 rounded-full text-body-md font-body-md font-semibold bg-primary text-on-primary transition-colors duration-150"
                    : "px-4 py-2 rounded-full text-body-md font-body-md font-medium bg-surface-container-lowest border border-outline-variant text-on-surface-variant hover:text-primary hover:bg-surface-container-low transition-colors duration-150"
                }
              >
                {tab.label}
              </button>
            );
          })}
        </section>

        {/* 3. 3-Column Grid of User Trip Cards */}
        {visibleTrips.length === 0 ? (
          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-10 text-center space-y-3">
            <p className="text-headline-sm text-on-surface">
              Chưa có tuyến đi nào
            </p>
            <p className="text-body-md text-on-surface-variant">
              Nhấn &ldquo;+ Tạo tuyến đi mới&rdquo; hoặc nhân bản từ Lịch trình
              Thổ địa bên dưới.
            </p>
          </div>
        ) : (
          <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {visibleTrips.map((trip) => (
              <article
                key={trip.id}
                className="bg-surface-container-lowest border border-outline-variant rounded-xl overflow-hidden flex flex-col"
              >
                <div className="relative w-full overflow-hidden bg-surface-container h-40">
                  <PlacePhoto photo={PROVINCE_PHOTOS[trip.cover_province_code ?? ""]} />
                  <div className="absolute top-3 left-3">
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-surface-container-lowest border border-outline-variant text-primary text-mono-sm font-mono-sm font-semibold">
                      <span className="w-1.5 h-1.5 rounded-full bg-primary-container" />
                      Lịch trình của bạn
                    </span>
                  </div>
                  <div className="absolute top-3 right-3">
                    <span className="inline-flex items-center px-2.5 py-1 rounded-full bg-surface-container-lowest/95 border border-outline-variant text-on-surface text-mono-sm font-mono-sm">
                      {formatTransportMode(trip.transport_mode)}
                    </span>
                  </div>
                </div>

                <div className="flex-1 flex flex-col justify-between space-y-5 p-5">
                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-body-sm text-on-surface-variant">
                      <span>
                        {formatDate(trip.start_date)} → {formatDate(trip.end_date)}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleDeleteTrip(trip.id, trip.title)}
                        className="text-on-surface-variant hover:text-error text-body-sm"
                        title="Xóa tuyến đi"
                      >
                        <span className="material-symbols-outlined text-[18px]">
                          delete
                        </span>
                      </button>
                    </div>
                    <h2 className="text-headline-sm font-headline-sm text-on-surface">
                      {trip.title}
                    </h2>
                    <p className="text-mono-md font-mono-md text-on-surface-variant">
                      {trip.stop_count} điểm dừng • {trip.active_share_count}{" "}
                      liên kết chia sẻ
                    </p>
                  </div>

                  <div className="pt-4 border-t border-outline-variant flex items-center gap-3">
                    <Link
                      href={`/trips/${trip.id}`}
                      className="flex-1 text-center py-2 px-3 rounded-lg bg-surface-container-lowest border border-outline-variant text-on-surface text-body-md font-body-md font-medium hover:bg-surface-container-low hover:border-primary-container transition-colors duration-150"
                    >
                      Chỉnh sửa tuyến
                    </Link>
                    <button
                      type="button"
                      onClick={() => handleQuickShare(trip.id)}
                      className="py-2 px-3.5 rounded-lg bg-surface-container-lowest border border-outline-variant text-primary text-body-md font-body-md font-medium hover:bg-surface-container-low transition-colors duration-150 inline-flex items-center gap-1.5"
                    >
                      <span className="material-symbols-outlined text-[16px]">
                        share
                      </span>
                      <span>Chia sẻ</span>
                    </button>
                  </div>
                </div>
              </article>
            ))}
          </section>
        )}

        {/* 4. Bottom Section: Lịch trình thổ địa nổi bật */}
        <section id="guide-templates" className="pt-4 space-y-5 scroll-mt-32">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
            <div className="space-y-1">
              <h2 className="text-headline-md font-headline-md text-on-surface">
                Lịch trình thổ địa nổi bật
              </h2>
              <p className="text-body-md font-body-md text-on-surface-variant">
                Các tuyến do hướng dẫn viên địa phương chia sẻ trên TripMind
              </p>
            </div>
            {isGuideRole(user?.role) && (
              <Link
                href="/guide/studio"
                className="text-body-md font-body-md font-semibold text-primary hover:underline inline-flex items-center gap-1"
              >
                <span>Mở trang hướng dẫn viên</span>
                <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                  arrow_forward
                </span>
              </Link>
            )}
          </div>

          {templates.length === 0 ? (
            <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-6 text-body-md text-on-surface-variant">
              Chưa có lịch trình mẫu được xuất bản.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
              {templates.map((tpl) => (
                <div
                  key={tpl.id}
                  className="bg-surface-container-lowest border border-outline-variant rounded-xl flex flex-col justify-between space-y-5 p-5"
                >
                  <div className="space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-primary-fixed border border-primary-fixed-dim text-on-primary-fixed-variant text-mono-sm font-mono-sm font-semibold">
                        {tpl.is_verified_local_guide && (
                          <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
                            check
                          </span>
                        )}
                                                {tpl.is_verified_local_guide
                          ? "Thổ địa xác thực"
                          : tpl.creator_name}
                      </span>
                      <span className="text-mono-sm font-mono-sm text-on-surface-variant">
                        {tpl.clone_count} lượt nhân bản
                      </span>
                    </div>
                    <h3 className="text-headline-sm font-headline-sm text-on-surface">
                      {tpl.title}
                    </h3>
                    <p className="text-body-md font-body-md text-on-surface-variant">
                      {tpl.description ||
                        "Khám phá lịch trình được chia sẻ bởi người địa phương."}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleCloneTemplate(tpl.id)}
                    className="w-full py-2.5 px-4 rounded-lg border border-outline-variant bg-surface-container-lowest text-on-surface text-body-md font-body-md font-medium hover:bg-surface-container-low hover:border-primary-container transition-colors duration-150"
                  >
                    Nhân bản tuyến này
                  </button>
                  {tpl.creator_guide_id && tpl.creator_guide_id !== user?.id && (
                    contactTemplateId === tpl.id && token
                      ? <GuideInquiryForm guideId={tpl.creator_guide_id} guideName={tpl.creator_name}
                          provinceCode={tpl.province_code} onCancel={() => setContactTemplateId(null)} />
                      : <button type="button" disabled={authLoading}
                          onClick={() => token ? setContactTemplateId(tpl.id) : router.push("/login")}
                          className="text-body-sm font-semibold text-primary underline">Liên hệ hướng dẫn viên</button>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
      <Footer />
    </>
  );
}
