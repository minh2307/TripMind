"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { LogOut, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { isAdminRole, isGuideRole, useAuth } from "@/lib/auth";

export function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutFailed, setLogoutFailed] = useState(false);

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

  const navItems = [
    { href: "/", label: "Trang chủ", show: true },
    { href: "/explore", label: "Khám phá bản đồ", show: true },
    { href: "/trips", label: "Tuyến đi của tôi", show: true },
    { href: "/guide/studio", label: "Lịch trình thổ địa", show: isGuideRole(user?.role) },
    { href: "/data-portal", label: "Dữ liệu 34 tỉnh", show: isAdminRole(user?.role) },
  ];

  return (
    <header className="sticky top-0 z-50 w-full bg-surface-container-lowest border-b border-outline-variant">
      <div className="h-16 flex items-center justify-between px-4 md:px-8 w-full">
        {/* Brand Logo */}
        <Link href="/" className="flex items-center gap-2.5 shrink-0">
          <div className="relative flex items-center justify-center w-8 h-8 rounded-lg bg-primary-fixed text-primary-container">
            <svg
              className="text-primary-container"
              fill="none"
              height="18"
              stroke="currentColor"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="1.5"
              viewBox="0 0 24 24"
              width="18"
            >
              <circle cx="12" cy="12" r="10" />
              <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
            </svg>
          </div>
          <span className="text-headline-sm font-headline-sm font-bold text-on-surface tracking-tight">
            TripMind
          </span>
        </Link>

        {/* Center Navigation Links */}
        <nav className="hidden md:flex items-center gap-6">
          {navItems
            .filter((item) => item.show)
            .map((item) => {
              const active =
                item.href === "/"
                  ? pathname === "/"
                  : pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={
                    active
                      ? "text-body-md font-body-md text-primary font-semibold border-b-2 border-primary pb-1 transition-colors duration-150"
                      : "text-body-md font-body-md text-on-surface-variant hover:text-primary transition-colors duration-150 pb-1"
                  }
                >
                  {item.label}
                </Link>
              );
            })}
        </nav>

        {/* Right CTAs / Auth Status */}
        <div className="flex items-center gap-3 shrink-0">
          {user ? (
            <>
              <div className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-surface-container-low border border-outline-variant text-body-sm">
                <ShieldCheck className="h-3.5 w-3.5 text-primary" />
                <span className="font-semibold text-on-surface">{user.display_name}</span>
                <span className="font-mono-sm px-1.5 py-0.5 rounded bg-primary-fixed text-on-primary-fixed-variant">
                  {({ TRAVELER: "Du khách", TOUR_GUIDE: "Thổ địa", DATA_ADMIN: "Quản trị viên", DATA_STEWARD: "Quản lý nội dung", DEMO_USER: "Tài khoản trải nghiệm" } as Record<string, string>)[user.role] || "Tài khoản"}
                </span>
              </div>
              <button
                type="button"
                onClick={handleLogout}
                disabled={loggingOut}
                aria-label="Đăng xuất"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-body-md font-medium border border-outline-variant text-on-surface hover:bg-surface-container-low transition-colors duration-150"
              >
                <LogOut className="h-4 w-4" />
                <span className="hidden sm:inline">Đăng xuất</span>
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className="hidden sm:inline-flex items-center justify-center px-3.5 py-2 rounded-lg text-body-md font-body-md font-medium text-on-surface hover:bg-surface-container-low transition-colors duration-150"
              >
                Đăng nhập
              </Link>
              <Link
                href="/register"
                className="inline-flex items-center justify-center px-4 py-2 rounded-lg text-body-md font-body-md font-semibold bg-tertiary-container hover:bg-tertiary text-on-tertiary transition-colors duration-150"
              >
                Đăng ký miễn phí
              </Link>
            </>
          )}
        </div>
      </div>

      {logoutFailed && user && (
        <p role="alert" className="w-full px-4 md:px-8 pb-2 text-sm text-error">
          Chưa thể đăng xuất. Vui lòng thử lại.
        </p>
      )}

      {/* Mobile Nav */}
      <div className="flex md:hidden items-center gap-2 overflow-x-auto border-t border-outline-variant bg-surface-container-low px-4 py-2 w-full">
        {navItems
          .filter((item) => item.show)
          .map((item) => {
            const active =
              item.href === "/"
                ? pathname === "/"
                : pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`whitespace-nowrap px-3 py-1 rounded-md text-body-sm font-medium ${
                  active
                    ? "bg-primary-fixed text-on-primary-fixed-variant font-semibold"
                    : "text-on-surface-variant"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
      </div>
    </header>
  );
}
