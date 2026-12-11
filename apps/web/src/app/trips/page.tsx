"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  BadgeCheck,
  Calendar,
  CopyPlus,
  Plus,
  Route as RouteIcon,
  Trash2,
} from "lucide-react";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface TripRow {
  id: string;
  title: string;
  start_date: string;
  end_date: string;
  transport_mode: string;
  stop_count: number;
  active_share_count: number;
}

interface GuideTemplateRow {
  id: string;
  creator_name: string;
  is_verified_local_guide: boolean;
  province_code: string;
  title: string;
  description: string | null;
  clone_count: number;
  stops_json: unknown[];
}

export default function TripsPage() {
  const router = useRouter();
  const { token, loading: authLoading } = useAuth();
  const [trips, setTrips] = useState<TripRow[]>([]);
  const [templates, setTemplates] = useState<GuideTemplateRow[]>([]);
  const [title, setTitle] = useState("");
  const [startDate, setStartDate] = useState("2026-12-20");
  const [endDate, setEndDate] = useState("2026-12-22");
  const [mode, setMode] = useState<"CAR" | "MOTORCYCLE" | "WALKING">("CAR");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cloneNotice, setCloneNotice] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const tplRes = await apiFetch<{ items: GuideTemplateRow[] }>("/api/v1/guide/templates");
      setTemplates(tplRes.items || []);
    } catch {
      // ignore if empty
    }
    if (!token) return;
    try {
      const tripRes = await apiFetch<{ items: TripRow[] }>("/api/v1/trips");
      setTrips(tripRes.items || []);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tải danh sách chuyến đi.");
    }
  }, [token]);

  useEffect(() => {
    if (!authLoading) {
      void loadData();
    }
  }, [authLoading, loadData]);

  async function handleCreateTrip(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (!token) {
      router.push("/login");
      return;
    }
    setCreating(true);
    try {
      const created = await apiFetch<{ id: string }>("/api/v1/trips", {
        method: "POST",
        body: JSON.stringify({
          title,
          start_date: startDate,
          end_date: endDate,
          transport_mode: mode,
        }),
      });
      setTitle("");
      router.push(`/trips/${created.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể tạo chuyến đi.");
    } finally {
      setCreating(false);
    }
  }

  async function handleDeleteTrip(id: string) {
    try {
      await apiFetch(`/api/v1/trips/${id}`, { method: "DELETE" });
      setTrips((prev) => prev.filter((t) => t.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể xóa chuyến đi.");
    }
  }

  async function handleCloneTemplate(tplId: string) {
    setCloneNotice(null);
    if (!token) {
      router.push("/login");
      return;
    }
    try {
      const res = await apiFetch<{ share_token: string; title: string }>(
        `/api/v1/guide/templates/${tplId}/clone`,
        { method: "POST", body: JSON.stringify({}) }
      );
      setCloneNotice(
        `Đã clone "${res.title}" (giữ nguyên attribution HDV). Live link: /shared/${res.share_token}`
      );
      void loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể clone lịch trình.");
    }
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand-ink">Chuyến đi & Tuyến đường Cá nhân</h1>
          <p className="text-sm text-slate-600">
            Tự tạo hành trình từ Gold DB, tính lộ trình Valhalla, quản lý Ngân sách M6/M8 & chia sẻ link.
          </p>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {!token && !authLoading && (
        <div className="rounded-xl border border-sky-200 bg-sky-50 p-4 text-sm text-brand-deep">
          Bạn chưa đăng nhập.{" "}
          <Link href="/login" className="font-bold underline">
            Đăng nhập
          </Link>{" "}
          để tạo và lưu chuyến đi cá nhân.
        </div>
      )}

      {/* Create Trip Form */}
      <form
        onSubmit={handleCreateTrip}
        className="rounded-2xl border border-brand-border bg-white p-5 shadow-sm"
      >
        <h2 className="flex items-center gap-2 text-base font-bold text-brand-ink">
          <Plus className="h-4 w-4 text-brand-primary" />
          Tạo chuyến đi mới
        </h2>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <input
            type="text"
            required
            minLength={2}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Tên chuyến đi (VD: Đà Nẵng - Hội An 3N2Đ)"
            className="rounded-lg border border-brand-border px-3 py-2 text-sm lg:col-span-2"
          />
          <input
            type="date"
            required
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="rounded-lg border border-brand-border px-3 py-2 text-sm"
          />
          <input
            type="date"
            required
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="rounded-lg border border-brand-border px-3 py-2 text-sm"
          />
          <div className="flex gap-2">
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as "CAR" | "MOTORCYCLE" | "WALKING")}
              className="rounded-lg border border-brand-border px-2.5 py-2 text-sm"
            >
              <option value="CAR">CAR</option>
              <option value="MOTORCYCLE">MOTORCYCLE</option>
              <option value="WALKING">WALKING</option>
            </select>
            <button
              type="submit"
              disabled={creating}
              className="flex-1 rounded-lg bg-brand-accent px-4 py-2 text-sm font-semibold text-white hover:bg-orange-700 disabled:opacity-60"
            >
              {creating ? "Đang tạo..." : "Tạo"}
            </button>
          </div>
        </div>
      </form>

      {/* Personal Trips List */}
      <section className="space-y-3">
        <h2 className="text-lg font-bold text-brand-ink">Danh sách chuyến đi của bạn</h2>
        {trips.length === 0 ? (
          <div className="rounded-xl border border-brand-border bg-white p-6 text-center text-sm text-slate-500">
            Chưa có chuyến đi nào. Hãy tạo chuyến đi mới ở trên.
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {trips.map((t) => (
              <div
                key={t.id}
                className="flex flex-col justify-between rounded-xl border border-brand-border bg-white p-5 shadow-sm"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-code rounded bg-sky-50 px-2 py-0.5 text-[11px] font-semibold text-brand-deep">
                      {t.transport_mode}
                    </span>
                    <span className="font-mono-code text-xs text-slate-500">
                      {t.stop_count} điểm dừng
                    </span>
                  </div>
                  <h3 className="mt-2 text-base font-bold text-brand-ink">{t.title}</h3>
                  <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-500">
                    <Calendar className="h-3.5 w-3.5" />
                    {t.start_date} → {t.end_date}
                  </p>
                </div>

                <div className="mt-4 flex items-center justify-between border-t border-brand-border pt-3">
                  <Link
                    href={`/trips/${t.id}`}
                    className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand-primary hover:underline"
                  >
                    <RouteIcon className="h-4 w-4" />
                    Mở trình chỉnh sửa
                  </Link>
                  <button
                    type="button"
                    onClick={() => handleDeleteTrip(t.id)}
                    title="Xóa chuyến đi"
                    className="rounded-lg p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Curated Local Guide Templates */}
      <section className="space-y-3">
        <div>
          <h2 className="text-lg font-bold text-brand-ink">Lịch trình Thổ địa (Clone 1 chạm)</h2>
          <p className="text-sm text-slate-500">
            Clone lộ trình từ HDV địa phương — tự động giữ nguyên attribution 35%/45%.
          </p>
        </div>

        {cloneNotice && (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
            {cloneNotice}
          </div>
        )}

        {templates.length === 0 ? (
          <div className="rounded-xl border border-brand-border bg-white p-5 text-sm text-slate-500">
            Chưa có Lịch trình Thổ địa nào được xuất bản.
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {templates.map((tpl) => (
              <div
                key={tpl.id}
                className="flex flex-col justify-between rounded-xl border border-brand-border bg-white p-5"
              >
                <div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-mono-code rounded bg-slate-100 px-2 py-0.5 text-slate-700">
                      Tỉnh {tpl.province_code}
                    </span>
                    <span className="font-mono-code text-slate-500">
                      {tpl.clone_count} lượt clone
                    </span>
                  </div>
                  <h3 className="mt-2 font-bold text-brand-ink">{tpl.title}</h3>
                  <p className="mt-1 flex items-center gap-1 text-xs text-slate-600">
                    {tpl.is_verified_local_guide && (
                      <BadgeCheck className="h-4 w-4 text-brand-primary" />
                    )}
                    <span>{tpl.creator_name}</span>
                    {tpl.is_verified_local_guide && (
                      <span className="rounded bg-sky-100 px-1.5 py-0.5 text-[10px] font-semibold text-brand-deep">
                        Thổ địa xác thực
                      </span>
                    )}
                  </p>
                  {tpl.description && (
                    <p className="mt-2 text-xs text-slate-500">{tpl.description}</p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => handleCloneTemplate(tpl.id)}
                  className="mt-4 inline-flex items-center justify-center gap-1.5 rounded-lg border border-brand-primary bg-sky-50 px-3 py-2 text-xs font-semibold text-brand-deep hover:bg-sky-100"
                >
                  <CopyPlus className="h-4 w-4" />
                  Clone Lịch trình
                </button>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
