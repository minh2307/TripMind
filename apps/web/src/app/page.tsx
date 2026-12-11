"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { apiFetch, DestinationItem } from "@/lib/api";
import { Footer } from "@/components/Footer";

const HOTSPOTS = [
  {
    name: "Đà Nẵng – Hội An",
    adminUnit: "48",
    fallbackCount: "180+ POI",
    colSpan: "md:col-span-3 h-72",
    img: "https://lh3.googleusercontent.com/aida-public/AB6AXuAIwJAd1XcudoQ8nXwlaMcLs89I31tyCacDwaoHBObEaj-FXB0727bue1qteku7juBFsFBsCpBq89lsCYMR3xLAG1-Wg1SwV19HLhiDpV-OxE5sSqlMzA_kwFyMRI6hjFs9lvP5xlYtARW7ADhlsDJjRgOcVA0dQEIeZgzh6BcOMEGhCCmkMfRbwhO_N98FSNw1RsuO7fFy1Jdr7aXh2od4NMLHKmUHIqx3kYPFUKwngOTErXLho7_FGrTW4yUFdk8",
  },
  {
    name: "Hà Nội",
    adminUnit: "01",
    fallbackCount: "175+ POI",
    colSpan: "md:col-span-3 h-72",
    img: "https://lh3.googleusercontent.com/aida-public/AB6AXuCq--CCUAX3QOSCxCburrbaJ41SOL-yetbRaY0PeLqRJ1Ew1-aB0WaISEk-AbGeImTlTbSz0bBJSVmxzF00s0_PHLp1wGhISRkr9QVYxeC3pTf7Ff93ANnJuBBdueV82xw2eB1LYGetLHoUUYaO_oU1bpAwtUTW8ofVYUphqcMQpAV1ClVCvcjyg0hFzrYwNHS-zkWsBwcqPB170BwbDSgHIWSh4mzXs1XyxCLCprLLwRiupLS2yBPBmoBALc6kORE",
  },
  {
    name: "Đà Lạt - Lâm Đồng",
    adminUnit: "68",
    fallbackCount: "140+ POI",
    colSpan: "md:col-span-2 h-64",
    img: "https://lh3.googleusercontent.com/aida-public/AB6AXuARMJPrBYMjyFiKWFrUuUdFlcuhPxNaB3QMRkeNo99YaBcCirR9EfIVJMIKuFbwOyBWuxelgkK1rsH4HOJW3LaGmKGOT2FDChhTg9fSe0mJNk0uO6alIedlt1XX2xpot1fx3zBcqwCMuqmCn60HAxg3JVhcH8Kl8Df3ce9bLyTrFt48ZDGXQLdcgk8sAS41XHayJQo0XPD3ET7avWWiAXwohte4OERLPRee5J9ZWYZaMPWFSoGrTolytogXsTIAoGw",
  },
  {
    name: "TP. Hồ Chí Minh",
    adminUnit: "79",
    fallbackCount: "185+ POI",
    colSpan: "md:col-span-2 h-64",
    img: "https://lh3.googleusercontent.com/aida-public/AB6AXuBLoKBeiJWxjyD14elkTAWIY004tjFTX3BIumgyJP4LDUuSk_boPyU7OWcbkykMS0KXB21cptudm8UYbQEGlbTu4qFi7HdITDx5bBog__yuArpHsbHLaaKGUPy3ytIy-gIKebWAXp7bS0vXlx93j3gFsJN5E0ZLXTm-xTA5kDFCvkweP7PehRAaP1q8ti_PJNRYjEhgDMZNAJbdR-VMSgNODjfJZGpXyE6bpVtk0JChfPWUcjGMIt-S-g-e4mQeQDE",
  },
  {
    name: "Đảo Phú Quốc - An Giang",
    adminUnit: "91",
    fallbackCount: "115+ POI",
    colSpan: "md:col-span-2 h-64",
    img: "https://lh3.googleusercontent.com/aida-public/AB6AXuCdJ5gMLSyzKfg_kWm4hQeFEn92qfMB8dBHur_K59i_sDOg34adxcBmcjB0zqbsZVCdtAag04A3gCsdqwDTpHrZrgfNQKP4dveOkwbeaZY203LfrlkMGm8J0As5UNaQCRxpSRsVnjrPDu9SrNVKzpMFZcEMywedlm5hgcl2gJ1SBDy2jtEjl8Bt05eAdo20z_-NN8o8vfktYmvSXy12dkJsgRLQ6UoOUi3HXhU0V4TeVlc5b72AsWVpoH61TxUuZg0",
  },
];

export default function LandingPage() {
  const [totalPois, setTotalPois] = useState<number | null>(null);
  const [featuredPoi, setFeaturedPoi] = useState<DestinationItem | null>(null);

  useEffect(() => {
    apiFetch<{ items: DestinationItem[]; total: number }>("/api/v1/destinations?page_size=4")
      .then((res) => {
        if (typeof res.total === "number") setTotalPois(res.total);
        if (res.items?.length) setFeaturedPoi(res.items[0]);
      })
      .catch(() => {});
  }, []);

  return (
    <>
      {/* 1. Hero Split Section */}
      <section className="max-w-7xl mx-auto px-4 md:px-8 py-12">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center">
          {/* Left Column */}
          <div className="lg:col-span-6 space-y-6">
            {/* Trust Pills */}
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-surface-container-lowest border border-outline-variant text-mono-sm font-mono-sm text-on-surface-variant">
                <svg className="text-primary-container" fill="none" height="13" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="13">
                  <path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z" />
                  <circle cx="12" cy="10" r="3" />
                </svg>
                34 tỉnh thành • NQ 202/2025
              </span>
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-surface-container-lowest border border-outline-variant text-mono-sm font-mono-sm text-on-surface-variant">
                <svg className="text-tertiary-container" fill="none" height="13" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="13">
                  <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
                </svg>
                {totalPois !== null ? `${totalPois} POI Gold xác thực` : "5 điểm nóng Golden Seed"}
              </span>
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-surface-container-lowest border border-outline-variant text-mono-sm font-mono-sm text-on-surface-variant">
                <svg className="text-primary" fill="none" height="13" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="13">
                  <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10" />
                  <path d="m9 12 2 2 4-4" />
                </svg>
                Non-OTA minh bạch
              </span>
            </div>

            {/* Headline */}
            <h1 className="font-headline-lg-mobile text-headline-lg-mobile md:font-headline-lg md:text-headline-lg text-on-surface">
              Lập lịch trình du lịch Việt Nam 0% ảo giác, từ dữ liệu sạch 34 tỉnh
            </h1>

            {/* Subheadline */}
            <p className="font-body-lg text-body-lg text-on-surface-variant max-w-xl">
              Kết hợp kho dữ liệu POI đã xác thực tọa độ, tự động chuyển đổi phương án Plan B khi
              thời tiết xấu và kết nối trực tiếp với mạng lưới Thổ địa bản địa.
            </p>

            {/* Action Buttons */}
            <div className="flex flex-wrap items-center gap-3 pt-2">
              <Link
                href="/trips"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-lg font-body-md text-body-md font-semibold bg-tertiary-container hover:bg-tertiary text-on-tertiary transition-colors duration-150"
              >
                <span>Bắt đầu tạo tuyến đi</span>
                <svg fill="none" height="16" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="16">
                  <path d="M5 12h14" />
                  <path d="m12 5 7 7-7 7" />
                </svg>
              </Link>
              <Link
                href="/explore"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-lg font-body-md text-body-md font-semibold bg-surface-container-lowest border border-outline-variant text-on-surface hover:bg-surface-container-low hover:border-primary-fixed-dim transition-colors duration-150"
              >
                <svg className="text-primary" fill="none" height="16" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="16">
                  <polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21" />
                  <line x1="9" x2="9" y1="3" y2="18" />
                  <line x1="15" x2="15" y1="6" y2="21" />
                </svg>
                <span>Khám phá bản đồ</span>
              </Link>
            </div>
          </div>

          {/* Right Column: Live Product UI Mockup */}
          <div className="lg:col-span-6">
            <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-4 space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-outline-variant">
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-full bg-primary-container" />
                  <span className="font-headline-sm text-headline-sm text-on-surface">
                    Tuyến Đà Nẵng – Hội An
                  </span>
                </div>
                <span className="font-mono-sm text-mono-sm text-on-surface-variant bg-surface-container-low px-2.5 py-1 rounded">
                  {featuredPoi
                    ? `${featuredPoi.latitude.toFixed(4)}° N, ${featuredPoi.longitude.toFixed(4)}° E`
                    : "16.0544° N, 108.2022° E"}
                </span>
              </div>

              <div className="relative rounded-lg overflow-hidden border border-outline-variant h-60 bg-surface-container-low">
                <img
                  alt="Bản đồ tuyến đường Đà Nẵng và Hội An"
                  className="w-full h-full object-cover"
                  src="https://lh3.googleusercontent.com/aida-public/AB6AXuA9CcnfF0HKLBfsNxlCwF0kr-XLoc_JNT9ibeeptvQpKX1jO7DcXc4mt3fNtXpFi3zQSyBnWsTvcjvz5jvpR2RvUG4zqFyHURdHNAhCXyhQO1IfqfOp9eo4OJPit6Q43vxP1YMzY_qpqWJDxeUXC7YI8PCZbMS6hircaD-JkXTanqBYbcMciTPtHmXxyxDiIJHm8Piof3rpCj3xgK0Zwl3Slt5U8DeM7nOn75p84sbgiJi0NhiP77IAso2ezW9Fs9g"
                />
                <div className="absolute top-3 left-3 bg-surface-container-lowest/95 border border-outline-variant rounded-lg px-3 py-1.5 flex items-center gap-2">
                  <svg className="text-primary-container" fill="none" height="14" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="14">
                    <circle cx="6" cy="19" r="3" />
                    <path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15" />
                    <circle cx="18" cy="5" r="3" />
                  </svg>
                  <span className="font-mono-sm text-mono-sm text-on-surface">
                    Valhalla 18 phút • 12.4 km
                  </span>
                </div>
              </div>

              <div className="bg-surface border border-outline-variant rounded-lg p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="font-body-md text-body-md font-semibold text-on-surface">
                      {featuredPoi
                        ? `${featuredPoi.canonical_name} → Phố cổ Hội An`
                        : "Ngũ Hành Sơn → Phố cổ Hội An"}
                    </span>
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-primary-fixed text-on-primary-fixed-variant font-mono-sm text-mono-sm">
                      <svg fill="none" height="12" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="12">
                        <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
                        <polyline points="22 4 12 14.01 9 11.01" />
                      </svg>
                      Verified
                    </span>
                  </div>
                  <p className="font-body-sm text-body-sm text-on-surface-variant">
                    Tọa độ chuẩn xác • Giờ mở cửa xác minh Gold DB
                  </p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="px-2.5 py-1 rounded-md bg-surface-container-lowest border border-outline-variant font-mono-md text-mono-md text-primary font-semibold">
                    DQ {featuredPoi ? `${featuredPoi.data_quality_score}/100` : "96/100"}
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 2. 5 Điểm nóng Golden Seed Photo Grid */}
      <section className="max-w-7xl mx-auto px-4 md:px-8 py-8 md:py-10">
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 mb-8">
          <div>
            <span className="font-mono-sm text-mono-sm text-primary uppercase tracking-wider">
              Golden Seed Dataset
            </span>
            <h2 className="font-headline-md text-headline-md text-on-surface mt-1">
              5 Điểm nóng du lịch đã chuẩn hóa
            </h2>
          </div>
          <p className="font-body-md text-body-md text-on-surface-variant max-w-md">
            Dữ liệu POI được kiểm định thực địa, sẵn sàng cho thuật toán định tuyến và gợi ý lịch
            trình.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-6 gap-4">
          {HOTSPOTS.map((spot) => (
            <Link
              key={spot.name}
              href={`/explore?admin_unit=${spot.adminUnit}`}
              className={`${spot.colSpan} relative rounded-xl overflow-hidden border border-outline-variant group block`}
            >
              <img
                alt={spot.name}
                className="w-full h-full object-cover transition-transform duration-300 group-hover:scale-105"
                src={spot.img}
              />
              <div className="absolute inset-0 bg-gradient-to-t from-on-primary-fixed/80 via-on-primary-fixed/20 to-transparent" />
              <div className="absolute bottom-4 left-4 right-4 flex items-center justify-between">
                <span className="font-headline-sm text-headline-sm text-on-primary">{spot.name}</span>
                <span className="px-2.5 py-1 rounded-md bg-surface-container-lowest/90 text-on-surface font-mono-sm text-mono-sm border border-outline-variant">
                  {spot.fallbackCount}
                </span>
              </div>
            </Link>
          ))}
        </div>
      </section>

      {/* 3. 3 Core Value Pillars Cards */}
      <section className="max-w-7xl mx-auto px-4 md:px-8 py-8 md:py-12">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {/* Card 1 */}
          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-6 flex flex-col justify-between space-y-6">
            <div className="space-y-3">
              <div className="w-10 h-10 rounded-lg bg-primary-fixed flex items-center justify-center text-primary">
                <svg fill="none" height="20" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="20">
                  <path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242" />
                  <path d="M16 14v6" />
                  <path d="M8 14v6" />
                  <path d="M12 16v6" />
                </svg>
              </div>
              <h3 className="font-headline-sm text-headline-sm text-on-surface">
                Tự tạo tuyến đi &amp; AI Plan B
              </h3>
              <p className="font-body-md text-body-md text-on-surface-variant">
                Tự động hoán đổi điểm tham quan ngoài trời sang điểm trong nhà tương đương khi có
                cảnh báo mưa.
              </p>
            </div>
            <div className="bg-surface border border-outline-variant rounded-lg p-3 space-y-2">
              <div className="flex items-center justify-between font-mono-sm text-mono-sm text-on-surface-variant">
                <span>14:00 • Cảnh báo mưa 85%</span>
                <span className="text-tertiary font-semibold">Plan B</span>
              </div>
              <div className="flex items-center gap-2 text-body-sm font-body-sm">
                <span className="line-through text-on-surface-variant">Bãi biển Mỹ Khê</span>
                <svg className="text-primary-container shrink-0" fill="none" height="14" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="14">
                  <path d="M5 12h14" />
                  <path d="m12 5 7 7-7 7" />
                </svg>
                <span className="font-semibold text-primary">Bảo tàng Chăm</span>
              </div>
            </div>
          </div>

          {/* Card 2 */}
          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-6 flex flex-col justify-between space-y-6">
            <div className="space-y-3">
              <div className="w-10 h-10 rounded-lg bg-tertiary-fixed flex items-center justify-center text-tertiary">
                <svg fill="none" height="20" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="20">
                  <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
                  <circle cx="9" cy="7" r="4" />
                  <path d="M22 21v-2a4 4 0 0 0-3-3.87" />
                  <path d="M16 3.13a4 4 0 0 1 0 7.75" />
                </svg>
              </div>
              <h3 className="font-headline-sm text-headline-sm text-on-surface">
                Thổ địa xác thực &amp; Chia sẻ 45%
              </h3>
              <p className="font-body-md text-body-md text-on-surface-variant">
                Lịch trình được biên soạn bởi người bản địa có kiểm định thực tế, chia sẻ doanh thu
                minh bạch.
              </p>
            </div>
            <div className="bg-surface border border-outline-variant rounded-lg p-3 flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-body-sm text-body-sm font-semibold text-on-surface">
                <svg className="text-primary-container" fill="none" height="15" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="15">
                  <path d="M3.85 8.62a4 4 0 0 1 4.78-4.77 4 4 0 0 1 6.74 0 4 4 0 0 1 4.78 4.78 4 4 0 0 1 0 6.74 4 4 0 0 1-4.77 4.78 4 4 0 0 1-6.75 0 4 4 0 0 1-4.78-4.77 4 4 0 0 1 0-6.76Z" />
                  <path d="m9 12 2 2 4-4" />
                </svg>
                Verified Local Guide
              </span>
              <span className="px-2.5 py-1 rounded-full bg-tertiary-fixed text-on-tertiary-fixed-variant font-mono-sm text-mono-sm font-semibold">
                45% Revenue Share
              </span>
            </div>
          </div>

          {/* Card 3 */}
          <div className="bg-surface-container-lowest border border-outline-variant rounded-xl p-6 flex flex-col justify-between space-y-6">
            <div className="space-y-3">
              <div className="w-10 h-10 rounded-lg bg-surface-container flex items-center justify-center text-primary">
                <svg fill="none" height="20" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="20">
                  <ellipse cx="12" cy="5" rx="9" ry="3" />
                  <path d="M3 5V19A9 3 0 0 0 21 19V5" />
                  <path d="M3 12A9 3 0 0 0 21 12" />
                </svg>
              </div>
              <h3 className="font-headline-sm text-headline-sm text-on-surface">
                Thông tin 34 tỉnh xác thực
              </h3>
              <p className="font-body-md text-body-md text-on-surface-variant">
                Mọi địa điểm, giờ mở cửa và giá vé đều được kiểm chứng thực tế qua nhiều bước, loại
                bỏ hoàn toàn quán đóng cửa hay thông tin sai lệch.
              </p>
            </div>
            <div className="bg-surface border border-outline-variant rounded-lg p-3 flex items-center justify-between gap-1 font-mono-sm text-mono-sm">
              <span className="px-2 py-1 rounded bg-surface-container-lowest border border-outline-variant text-on-surface-variant">
                Thu thập
              </span>
              <svg className="text-outline" fill="none" height="14" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="14">
                <path d="M5 12h14" />
                <path d="m12 5 7 7-7 7" />
              </svg>
              <span className="px-2 py-1 rounded bg-surface-container-lowest border border-outline-variant text-on-surface">
                Kiểm chứng
              </span>
              <svg className="text-outline" fill="none" height="14" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.5" viewBox="0 0 24 24" width="14">
                <path d="M5 12h14" />
                <path d="m12 5 7 7-7 7" />
              </svg>
              <span className="px-2 py-1 rounded bg-primary-fixed text-on-primary-fixed-variant font-semibold">
                Chuẩn xác (96%+)
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* 4. Climax CTA Band */}
      <section className="bg-on-primary-fixed text-on-primary relative overflow-hidden py-12">
        <img
          alt="Phong cảnh du lịch Việt Nam"
          className="absolute inset-0 w-full h-full object-cover opacity-25 blur-sm pointer-events-none"
          src="https://lh3.googleusercontent.com/aida-public/AB6AXuBMYZgNz-sLtSsjubgmjBd9z3Qrt7rS4miMCBHMu63ho9YnPoBCrAp9TdO1fSi9b0vEUaxJSjBGuIiySBhL15wpNvaWJzVFEaM4SUc7UVmsA2Sh22TQ3OSXSz_ahZoz3OXGMR4qwRB_2QJL0NU7fnnxxzIe67WXA4j3zg7ZUmQ3OLaIt6ItHna89nID4kHUyEZhKCsew2WkJlA2gqBqqKEUuBAOv7NILwVgcFfja11l"
        />
        <div className="max-w-7xl mx-auto px-4 md:px-8 flex flex-col md:flex-row items-center justify-between gap-8 relative z-10">
          <div className="space-y-3 max-w-2xl text-center md:text-left">
            <h2 className="font-headline-md text-headline-md md:font-headline-lg md:text-headline-lg text-on-primary">
              Sẵn sàng cho hành trình Việt Nam không ảo giác?
            </h2>
            <p className="font-body-lg text-body-lg text-primary-fixed-dim">
              Tham gia cùng cộng đồng du khách dữ liệu và Thổ địa bản địa trên 34 tỉnh thành.
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-4 shrink-0">
            <Link
              href="/register"
              className="px-6 py-3 rounded-lg font-body-md text-body-md font-semibold bg-tertiary-container hover:bg-tertiary text-on-tertiary transition-colors duration-150"
            >
              Đăng ký miễn phí
            </Link>
            <Link
              href="/register?role=TOUR_GUIDE"
              className="px-6 py-3 rounded-lg font-body-md text-body-md font-semibold border border-on-primary text-on-primary hover:bg-on-primary-fixed-variant transition-colors duration-150"
            >
              Trở thành Thổ địa
            </Link>
          </div>
        </div>
      </section>

      <Footer />
    </>
  );
}
