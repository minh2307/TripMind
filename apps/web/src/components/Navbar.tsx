"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Compass,
  Database,
  LogOut,
  Map,
  Route as RouteIcon,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { isAdminRole, isGuideRole, useAuth } from "@/lib/auth";

export function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();

  const navItems = [
    { href: "/", label: "Tổng quan", icon: Compass, show: true },
    { href: "/explore", label: "Bản đồ & AI", icon: Map, show: true },
    { href: "/trips", label: "Chuyến đi", icon: RouteIcon, show: true },
    {
      href: "/guide/studio",
      label: "Guide Studio",
      icon: UserCheck,
      show: isGuideRole(user?.role),
    },
    {
      href: "/data-portal",
      label: "Data Portal",
      icon: Database,
      show: isAdminRole(user?.role),
    },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-brand-border bg-white/95 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex items-center gap-2 font-bold text-brand-ink">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-primary text-white">
              <Compass className="h-5 w-5" />
            </span>
            <span className="text-lg tracking-tight">
              TripMind <span className="text-brand-primary">AI</span>
            </span>
          </Link>

          <nav className="hidden items-center gap-1 md:flex">
            {navItems
              .filter((item) => item.show)
              .map((item) => {
                const Icon = item.icon;
                const active =
                  item.href === "/"
                    ? pathname === "/"
                    : pathname === item.href || pathname.startsWith(`${item.href}/`);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                      active
                        ? "bg-sky-50 text-brand-deep"
                        : "text-slate-600 hover:bg-slate-100 hover:text-brand-ink"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {item.label}
                  </Link>
                );
              })}
          </nav>
        </div>

        <div className="flex items-center gap-3">
          {user ? (
            <>
              <div className="hidden items-center gap-2 rounded-lg border border-brand-border bg-brand-subtle px-3 py-1.5 text-xs sm:flex">
                <ShieldCheck className="h-3.5 w-3.5 text-brand-primary" />
                <span className="font-semibold text-brand-ink">{user.display_name}</span>
                <span className="font-mono-code rounded bg-sky-100 px-1.5 py-0.5 text-[11px] font-medium text-brand-deep">
                  {user.role}
                </span>
              </div>
              <button
                type="button"
                onClick={() => {
                  logout();
                  router.push("/");
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-brand-border bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                <LogOut className="h-4 w-4" />
                <span className="hidden sm:inline">Đăng xuất</span>
              </button>
            </>
          ) : (
            <div className="flex items-center gap-2">
              <Link
                href="/login"
                className="rounded-lg border border-brand-border bg-white px-3.5 py-1.5 text-sm font-medium text-brand-ink hover:bg-slate-50"
              >
                Đăng nhập
              </Link>
              <Link
                href="/register"
                className="rounded-lg bg-brand-accent px-3.5 py-1.5 text-sm font-semibold text-white hover:bg-orange-700"
              >
                Đăng ký
              </Link>
            </div>
          )}
        </div>
      </div>

      {/* Mobile secondary nav */}
      <div className="flex items-center gap-1 overflow-x-auto border-t border-brand-border bg-brand-subtle px-4 py-1.5 md:hidden">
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
                className={`whitespace-nowrap rounded-md px-2.5 py-1 text-xs font-medium ${
                  active ? "bg-sky-100 text-brand-deep" : "text-slate-600"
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
