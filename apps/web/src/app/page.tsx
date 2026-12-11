"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  Compass,
  Database,
  MapPin,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Wallet,
} from "lucide-react";
import { apiFetch, DestinationItem, formatVnd } from "@/lib/api";

export default function LandingPage() {
  const [samplePois, setSamplePois] = useState<DestinationItem[]>([]);
  const [totalPois, setTotalPois] = useState<number | null>(null);

  useEffect(() => {
    apiFetch<{ items: DestinationItem[]; total: number }>("/api/v1/destinations?page_size=4")
      .then((res) => {
        setSamplePois(res.items || []);
        setTotalPois(typeof res.total === "number" ? res.total : null);
      })
      .catch(() => {
        // Public landing stays functional even if API is temporarily offline
      });
  }, []);

  return (
    <div className="space-y-12 py-4">
      {/* Hero */}
      <section className="rounded-2xl border border-brand-border bg-white p-8 shadow-sm md:p-12">
        <div className="grid gap-8 lg:grid-cols-12 lg:items-center">
          <div className="space-y-5 lg:col-span-7">
            <div className="inline-flex items-center gap-2 rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-xs font-semibold text-brand-deep">
              <ShieldCheck className="h-4 w-4 text-brand-primary" />
              Dữ liệu chuẩn hóa 34 Tỉnh/Thành (NQ 202/2025/QH15) & Gold Data Lakehouse
            </div>
            <h1 className="text-3xl font-extrabold tracking-tight text-brand-ink sm:text-5xl">
              Lên lịch trình Việt Nam{" "}
              <span className="text-brand-primary">chuẩn xác từng tọa độ</span>
            </h1>
            <p className="max-w-2xl text-base leading-relaxed text-slate-600">
              TripMind AI kết hợp Gold PostGIS 34 tỉnh, định tuyến Valhalla, Trợ lý Tri thức
              RAG M9 (0% hallucination), Lịch trình Thổ địa xác thực và Quản lý Ngân sách
              nhóm Zero-Sum VND — minh bạch, không thu phí ẩn OTA.
            </p>
            <div className="flex flex-wrap gap-3 pt-2">
              <Link
                href="/explore"
                className="inline-flex items-center gap-2 rounded-xl bg-brand-accent px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-orange-700"
              >
                Khám phá Bản đồ & AI
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                href="/trips"
                className="inline-flex items-center gap-2 rounded-xl border border-brand-border bg-white px-5 py-3 text-sm font-semibold text-brand-ink hover:bg-slate-50"
              >
                Tự tạo tuyến đi cá nhân
              </Link>
              <Link
                href="/register"
                className="inline-flex items-center gap-2 rounded-xl border border-sky-200 bg-sky-50 px-5 py-3 text-sm font-semibold text-brand-deep hover:bg-sky-100"
              >
                Đăng ký tài khoản
              </Link>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 lg:col-span-5">
            <div className="rounded-xl border border-brand-border bg-brand-subtle p-4">
              <p className="text-xs font-medium text-slate-500">Độ phủ hành chính</p>
              <p className="font-mono-code mt-1 text-2xl font-bold text-brand-deep">34 Tỉnh</p>
              <p className="mt-1 text-xs text-slate-500">Hỗ trợ alias 63 tỉnh/huyện cũ</p>
            </div>
            <div className="rounded-xl border border-brand-border bg-brand-subtle p-4">
              <p className="text-xs font-medium text-slate-500">Gold POIs đã xác minh</p>
              <p className="font-mono-code mt-1 text-2xl font-bold text-brand-primary">
                {totalPois !== null ? totalPois : "Gold DB"}
              </p>
              <p className="mt-1 text-xs text-slate-500">Có nguồn gốc & điểm DQ</p>
            </div>
            <div className="rounded-xl border border-brand-border bg-brand-subtle p-4">
              <p className="text-xs font-medium text-slate-500">AI Planner & RAG M9</p>
              <p className="font-mono-code mt-1 text-2xl font-bold text-emerald-600">0% Ảo</p>
              <p className="mt-1 text-xs text-slate-500">pgvector HNSW + 7 Gold Tools</p>
            </div>
            <div className="rounded-xl border border-brand-border bg-brand-subtle p-4">
              <p className="text-xs font-medium text-slate-500">Chia sẻ Thổ địa</p>
              <p className="font-mono-code mt-1 text-2xl font-bold text-brand-accent">35% / 45%</p>
              <p className="mt-1 text-xs text-slate-500">4 nhóm Affiliate minh bạch</p>
            </div>
          </div>
        </div>
      </section>

      {/* 4 Core Pillars */}
      <section className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        {[
          {
            icon: Compass,
            title: "Bản đồ Gold & Plan B",
            desc: "Tìm POI theo tên 34 tỉnh mới hoặc 63 tỉnh cũ, gửi báo lỗi thực địa lên Kafka và đổi điểm Plan B quanh bán kính.",
          },
          {
            icon: Sparkles,
            title: "AI Planner & RAG M9",
            desc: "Mọi địa điểm AI đề xuất đều đối chiếu 100% Gold PostGIS và kèm trích dẫn nguồn xác thực.",
          },
          {
            icon: UserCheck,
            title: "Lịch trình Thổ địa",
            desc: "Clone lộ trình từ Hướng dẫn viên bản địa, theo dõi Live Itinerary Plan B và ghim cổng đón.",
          },
          {
            icon: Wallet,
            title: "Ngân sách M6 & Chia tiền M8",
            desc: "Kiểm soát chi tiêu 4 nhóm VND (cảnh báo 80%/100%) và bù trừ công nợ Zero-Sum Non-OTA.",
          },
        ].map((item) => {
          const Icon = item.icon;
          return (
            <div
              key={item.title}
              className="rounded-xl border border-brand-border bg-white p-5 shadow-sm"
            >
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-sky-50 text-brand-primary">
                <Icon className="h-5 w-5" />
              </div>
              <h2 className="mt-3 text-base font-bold text-brand-ink">{item.title}</h2>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{item.desc}</p>
            </div>
          );
        })}
      </section>

      {/* Live Gold Seed Preview */}
      {samplePois.length > 0 && (
        <section className="rounded-2xl border border-brand-border bg-white p-6 shadow-sm">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-lg font-bold text-brand-ink">Điểm đến Gold DB tiêu biểu</h2>
              <p className="text-sm text-slate-500">
                Truy vấn trực tiếp từ PostgreSQL/PostGIS Gold Serving API
              </p>
            </div>
            <Link
              href="/explore"
              className="inline-flex items-center gap-1 text-sm font-semibold text-brand-primary hover:underline"
            >
              Mở bản đồ đầy đủ
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {samplePois.map((poi) => (
              <div
                key={poi.destination_id}
                className="rounded-xl border border-brand-border bg-brand-subtle p-4"
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="font-mono-code rounded bg-sky-100 px-2 py-0.5 text-[11px] font-semibold text-brand-deep">
                    {poi.category}
                  </span>
                  <span className="font-mono-code text-xs font-semibold text-emerald-700">
                    DQ {poi.data_quality_score}
                  </span>
                </div>
                <h3 className="mt-2 font-bold text-brand-ink">{poi.canonical_name}</h3>
                <p className="mt-1 flex items-center gap-1 text-xs text-slate-500">
                  <MapPin className="h-3.5 w-3.5 text-brand-primary" />
                  Tỉnh {poi.province_code} • {poi.primary_source}
                </p>
                <p className="mt-2 text-xs font-medium text-slate-700">
                  Vé tham khảo: {formatVnd(poi.estimated_ticket_price_vnd)}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Role Shortcuts */}
      <section className="grid gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-brand-border bg-white p-5">
          <p className="font-mono-code text-xs font-semibold text-brand-primary">TRAVELER</p>
          <h3 className="mt-1 font-bold text-brand-ink">Du khách tự túc</h3>
          <p className="mt-1 text-sm text-slate-600">
            Khám phá bản đồ, hỏi AI RAG M9, tự dựng tuyến đi & chia tiền nhóm Zero-Sum.
          </p>
          <Link
            href="/explore"
            className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-brand-primary hover:underline"
          >
            Vào /explore <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        <div className="rounded-xl border border-brand-border bg-white p-5">
          <p className="font-mono-code text-xs font-semibold text-brand-accent">TOUR_GUIDE</p>
          <h3 className="mt-1 font-bold text-brand-ink">Hướng dẫn viên Thổ địa</h3>
          <p className="mt-1 text-sm text-slate-600">
            Xuất bản Lịch trình Thổ địa, điều phối Live Plan B và theo dõi hoa hồng 35%/45%.
          </p>
          <Link
            href="/guide/studio"
            className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-brand-accent hover:underline"
          >
            Vào /guide/studio <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        <div className="rounded-xl border border-brand-border bg-white p-5">
          <p className="font-mono-code text-xs font-semibold text-slate-700">ADMIN</p>
          <h3 className="mt-1 font-bold text-brand-ink">Quản trị Dữ liệu Lakehouse</h3>
          <p className="mt-1 text-sm text-slate-600">
            Theo dõi Scorecard 34 tỉnh, Data Lineage, PipelineRun & hàng đợi Quarantine.
          </p>
          <Link
            href="/data-portal"
            className="mt-3 inline-flex items-center gap-1 text-sm font-semibold text-brand-deep hover:underline"
          >
            Vào /data-portal <Database className="h-3.5 w-3.5" />
          </Link>
        </div>
      </section>
    </div>
  );
}
