"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { LogOut, Search, ShieldCheck } from "lucide-react";
import { FormEvent, useState } from "react";
import { isAdminRole, isGuideRole, useAuth } from "@/lib/auth";

export function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutFailed, setLogoutFailed] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  if (
    pathname === "/login" ||
    pathname === "/register" ||
    pathname?.startsWith("/login/") ||
    pathname?.startsWith("/register/")
  ) {
    return null;
  }

  async function handleLogout() {
    setLoggingOut(true);
    setLogoutFailed(false);
    try {
      await logout();
      router.push("/");
    } catch {
      setLogoutFailed(true);
    } finally {
      setLoggingOut(false);
    }
  }

  function handleSearchSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const trimmed = searchQuery.trim();
    if (trimmed) {
      router.push(`/explore?q=${encodeURIComponent(trimmed)}`);
    } else {
      router.push("/explore");
    }
  }

  const navItems = [
    { href: "/", label: "Hỏi AI", show: true },
    { href: "/explore", label: "Khám phá", show: true },
    { href: "/trips", label: "Lịch trình", show: true },
    { href: "/guide/studio", label: "Hướng dẫn viên", show: isGuideRole(user?.role) },
    { href: "/data-portal", label: "Dữ liệu 34 tỉnh", show: isAdminRole(user?.role) },
  ];

  const isNavActive = (href: string) => {
    if (href === "/") {
      return pathname === "/" || pathname === "/ai";
    }
    return pathname === href || pathname.startsWith(`${href}/`);
  };

  return (
    <header className="sticky top-0 z-50 w-full bg-transparent pointer-events-none">
      <div className="w-full px-4 md:px-8 pt-4 pb-2 pointer-events-auto">
        <div className="max-w-7xl mx-auto bg-white/95 backdrop-blur-md rounded-full shadow-md border border-[#E2E8F0] px-4 md:px-6 h-16 flex items-center justify-between gap-4">
          {/* Left: Logo + Compact Search Pill */}
          <div className="flex items-center gap-3 shrink-0">
            <Link href="/" className="flex items-center gap-2 shrink-0">
              <div className="flex items-center justify-center w-9 h-9 rounded-full bg-[#E0F2FE] text-[#006591]">
                <svg
                  fill="none"
                  height="20"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  viewBox="0 0 24 24"
                  width="20"
                >
                  <circle cx="12" cy="12" r="10" />
                  <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
                </svg>
              </div>
              <span className="text-lg font-extrabold text-[#0F172A] tracking-tight">
                TripMind
              </span>
            </Link>

            <form
              noValidate
              onSubmit={handleSearchSubmit}
              className="hidden xl:flex items-center gap-2 bg-[#F8FAFC] border border-[#E2E8F0] rounded-full px-3.5 py-1.5 w-52"
            >
              <Search className="h-3.5 w-3.5 text-[#0F172A]/50 shrink-0" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Tìm điểm đến, lịch trình..."
                aria-label="Tìm điểm đến, lịch trình"
                className="bg-transparent border-0 p-0 text-xs text-[#0F172A] placeholder:text-[#0F172A]/50 focus:outline-none focus:ring-0 w-full"
              />
            </form>
          </div>

          {/* Center Navigation Links */}
          <nav className="hidden lg:flex items-center gap-7">
            {navItems
              .filter((item) => item.show)
              .map((item) => {
                const active = isNavActive(item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={
                      active
                        ? "text-sm font-bold text-[#006591] transition-colors whitespace-nowrap"
                        : "text-sm font-medium text-[#0F172A]/80 hover:text-[#0EA5E9] transition-colors whitespace-nowrap"
                    }
                  >
                    {item.label}
                  </Link>
                );
              })}
          </nav>

          {/* Right CTAs / Auth Status */}
          <div className="flex items-center gap-2.5 shrink-0">
            {user ? (
              <>
                <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#F8FAFC] border border-[#E2E8F0] text-xs">
                  <ShieldCheck className="h-3.5 w-3.5 text-[#006591]" />
                  <span className="font-semibold text-[#0F172A]">{user.display_name}</span>
                  <span className="font-mono-sm px-2 py-0.5 rounded-full bg-[#E0F2FE] text-[#0369A1] font-semibold">
                    {({
                      TRAVELER: "Du khách",
                      TOUR_GUIDE: "Thổ địa",
                      DATA_ADMIN: "Quản trị viên",
                      DATA_STEWARD: "Quản lý nội dung",
                      DEMO_USER: "Tài khoản trải nghiệm",
                    } as Record<string, string>)[user.role] || "Tài khoản"}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={handleLogout}
                  disabled={loggingOut}
                  aria-label="Đăng xuất"
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full text-sm font-semibold border border-[#E2E8F0] bg-white text-[#0F172A] hover:bg-[#F8FAFC] transition-colors"
                >
                  <LogOut className="h-4 w-4" />
                  <span className="hidden sm:inline">Đăng xuất</span>
                </button>
              </>
            ) : (
              <>
                <Link
                  href="/login"
                  className="hidden sm:inline-flex items-center justify-center px-3.5 py-1.5 rounded-full text-sm font-semibold text-[#0F172A] hover:bg-[#F8FAFC] transition-colors"
                >
                  Đăng nhập
                </Link>
                <Link
                  href="/register"
                  className="inline-flex items-center justify-center px-4 py-2 rounded-full text-sm font-semibold text-white bg-[#0EA5E9] hover:bg-[#006591] shadow-sm transition-colors whitespace-nowrap"
                >
                  Bắt đầu miễn phí
                </Link>
                <button
                  type="button"
                  aria-label="Ngôn ngữ Tiếng Việt"
                  className="hidden sm:inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full text-xs font-semibold text-[#0F172A] bg-[#F8FAFC] border border-[#E2E8F0] hover:bg-white transition-colors"
                >
                  <span>VI</span>
                  <span className="text-[10px]">▾</span>
                </button>
              </>
            )}
          </div>
        </div>
      </div>

      {logoutFailed && user && (
        <p role="alert" className="max-w-7xl mx-auto px-6 pb-2 text-sm text-error pointer-events-auto">
          Chưa thể đăng xuất. Vui lòng thử lại.
        </p>
      )}

      {/* Mobile Nav */}
      <div className="flex lg:hidden items-center gap-2 overflow-x-auto px-4 pb-2 w-full pointer-events-auto">
        <div className="mx-auto flex items-center gap-1.5 bg-white/95 backdrop-blur-md border border-[#E2E8F0] rounded-full px-3 py-1.5 shadow-sm">
          {navItems
            .filter((item) => item.show)
            .map((item) => {
              const active = isNavActive(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`whitespace-nowrap px-3 py-1 rounded-full text-xs font-semibold transition-colors ${
                    active
                      ? "bg-[#E0F2FE] text-[#006591]"
                      : "text-[#0F172A]/80 hover:text-[#0EA5E9]"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
        </div>
      </div>
    </header>
  );
}
