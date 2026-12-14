"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { ArrowLeft, Eye, EyeOff, ShieldAlert } from "lucide-react";
import { ApiError } from "@/lib/api";
import { getDefaultRouteForRole, useAuth } from "@/lib/auth";
import { FieldError } from "@/components/FieldError";
import {
  FieldErrors,
  hasValidationErrors,
  validateEmail,
  validateOneOf,
  validatePassword,
  validateRequiredText,
} from "@/lib/validation";

type AuthField = "displayName" | "role" | "email" | "password";

export function AuthSplitScreen({ initialMode }: { initialMode: "login" | "register" }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { login, register } = useAuth();

  const [mode, setMode] = useState<"login" | "register">(initialMode);
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"TRAVELER" | "TOUR_GUIDE">("TRAVELER");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors<AuthField>>({});

  useEffect(() => {
    const qRole = searchParams.get("role");
    if (qRole === "TOUR_GUIDE") {
      setRole("TOUR_GUIDE");
    }
  }, [searchParams]);

  function clearFieldError(field: AuthField) {
    setFieldErrors((prev) => (prev[field] ? { ...prev, [field]: undefined } : prev));
  }

  function validateForm(): FieldErrors<AuthField> {
    const next: FieldErrors<AuthField> = {
      email: validateEmail(email),
      password: validatePassword(password, { min: 8, max: 128 }),
    };
    if (mode === "register") {
      next.displayName = validateRequiredText(displayName, "họ và tên", { min: 2, max: 120 });
      next.role = validateOneOf(role, ["TRAVELER", "TOUR_GUIDE"], "vai trò");
    }
    return next;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const nextErrors = validateForm();
    if (hasValidationErrors(nextErrors)) {
      setFieldErrors(nextErrors);
      return;
    }
    setFieldErrors({});
    setSubmitting(true);
    try {
      const cleanEmail = email.trim();
      const user =
        mode === "login"
          ? await login(cleanEmail, password)
          : await register({ email: cleanEmail, password, display_name: displayName.trim(), role });
      router.push(getDefaultRouteForRole(user.role));
    } catch (err) {
      if (err instanceof ApiError) {
        setError(`${err.message} (${err.errorCode})`);
      } else {
        setError("Không thể kết nối máy chủ API.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  function handleBack() {
    if (typeof window !== "undefined") {
      type NavEntry = { url?: string };
      type NavigationLike = {
        currentEntry?: { index?: number };
        entries?: () => NavEntry[];
      };
      const nav = (window as Window & { navigation?: NavigationLike }).navigation;
      if (nav?.entries && typeof nav.currentEntry?.index === "number") {
        const prev = nav.entries()[nav.currentEntry.index - 1];
        if (prev?.url?.startsWith(window.location.origin)) {
          router.back();
          return;
        }
        router.push("/");
        return;
      }
      if (window.history.length > 1) {
        router.back();
        return;
      }
    }
    router.push("/");
  }

  return (
    <div className="min-h-screen w-full grid grid-cols-1 lg:grid-cols-2 bg-white">
      {/* Left 50%: Ha Long Bay Visual & Value Props */}
      <section className="relative hidden lg:flex flex-col justify-between p-10 xl:p-14 overflow-hidden">
        <Image
          alt="Phong cảnh vịnh Hạ Long Việt Nam"
          className="object-cover"
          fill
          priority
          sizes="(min-width: 1024px) 50vw, 100vw"
          src="/images/halong-bay-auth.jpg"
        />
        <div
          className="absolute inset-0"
          style={{
            background:
              "linear-gradient(145deg, rgba(12, 74, 110, 0.78) 0%, rgba(14, 165, 233, 0.45) 55%, rgba(12, 74, 110, 0.80) 100%)",
          }}
        />
        <div className="relative z-10 flex items-center justify-between">
          <Link href="/" className="inline-flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-white/15 backdrop-blur-sm border border-white/25 flex items-center justify-center text-white">
              <svg fill="none" height="20" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" viewBox="0 0 24 24" width="20">
                <circle cx="12" cy="12" r="10" />
                <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
              </svg>
            </div>
            <span className="text-xl font-bold text-white tracking-tight">TripMind</span>
          </Link>
        </div>

        <div className="relative z-10 my-auto max-w-lg space-y-8">
          <h1 className="text-4xl xl:text-[42px] font-bold text-white leading-[1.2] tracking-tight">
            Lên kế hoạch du lịch Việt Nam thật dễ dàng
          </h1>
          <ul className="space-y-5">
            <li className="flex items-start gap-3.5">
              <div className="mt-0.5 w-9 h-9 rounded-lg bg-white/10 border border-white/20 flex items-center justify-center shrink-0 text-[#BAE6FD]">
                <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" viewBox="0 0 24 24">
                  <path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z" />
                  <circle cx="12" cy="10" r="3" />
                </svg>
              </div>
              <span className="text-base xl:text-lg font-medium text-white/95 leading-relaxed pt-1">
                Dữ liệu điểm đến đã xác minh tại 34 tỉnh thành
              </span>
            </li>
            <li className="flex items-start gap-3.5">
              <div className="mt-0.5 w-9 h-9 rounded-lg bg-white/10 border border-white/20 flex items-center justify-center shrink-0 text-[#BAE6FD]">
                <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" viewBox="0 0 24 24">
                  <path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242" />
                  <path d="M16 14v6" />
                  <path d="M8 14v6" />
                  <path d="M12 16v6" />
                </svg>
              </div>
              <span className="text-base xl:text-lg font-medium text-white/95 leading-relaxed pt-1">
                Tự động gợi ý phương án trong nhà khi trời mưa
              </span>
            </li>
            <li className="flex items-start gap-3.5">
              <div className="mt-0.5 w-9 h-9 rounded-lg bg-white/10 border border-white/20 flex items-center justify-center shrink-0 text-[#BAE6FD]">
                <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" viewBox="0 0 24 24">
                  <path d="M12 20h.01" />
                  <path d="M5 13a10 10 0 0 1 14 0" />
                  <path d="M8.5 16.5a5 5 0 0 1 7 0" />
                </svg>
              </div>
              <span className="text-base xl:text-lg font-medium text-white/95 leading-relaxed pt-1">
                Lưu ngoại tuyến &amp; Chia sẻ lịch trình một chạm
              </span>
            </li>
          </ul>
        </div>

        <div className="relative z-10 text-sm text-[#BAE6FD]/90">© 2026 TripMind Việt Nam</div>
      </section>

      {/* Right 50%: Clean White Auth Form */}
      <section className="bg-white flex flex-col px-6 py-6 sm:px-10">
        <div className="w-full max-w-[420px] mx-auto flex items-center justify-between pt-2 pb-6">
          <button
            type="button"
            onClick={handleBack}
            className="inline-flex items-center gap-2 px-3 py-1.5 -ml-3 rounded-lg text-sm font-medium text-[#475569] hover:text-[#0F172A] hover:bg-[#F1F5F9] transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Quay lại</span>
          </button>
          <Link href="/" className="lg:hidden inline-flex items-center gap-2 text-sm font-bold text-[#0F172A]">
            <span>TripMind</span>
          </Link>
        </div>

        <div className="w-full max-w-[420px] mx-auto my-auto space-y-6 pb-8">
          <div className="relative h-36 w-full overflow-hidden rounded-xl lg:hidden">
            <Image
              alt="Phong cảnh vịnh Hạ Long Việt Nam"
              className="object-cover"
              fill
              priority
              sizes="100vw"
              src="/images/halong-bay-auth.jpg"
            />
            <div
              className="absolute inset-0 flex items-end p-4"
              style={{
                background:
                  "linear-gradient(180deg, rgba(12, 74, 110, 0.15) 0%, rgba(12, 74, 110, 0.82) 100%)",
              }}
            >
              <p className="text-sm font-semibold text-white">
                Lên kế hoạch du lịch Việt Nam thật dễ dàng
              </p>
            </div>
          </div>
          {/* Login / Register Toggle */}
          <div className="grid grid-cols-2 p-1 rounded-lg bg-[#F8FAFC] border border-[#E2E8F0]">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
                setFieldErrors({});
              }}
              className={
                mode === "login"
                  ? "py-2.5 px-4 rounded-md text-sm font-semibold bg-[#F0F9FF] text-[#0EA5E9] border border-[#BAE6FD]/70 transition-colors"
                  : "py-2.5 px-4 rounded-md text-sm font-medium text-[#64748B] hover:text-[#0F172A] transition-colors"
              }
            >
              Đăng nhập
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError(null);
                setFieldErrors({});
              }}
              className={
                mode === "register"
                  ? "py-2.5 px-4 rounded-md text-sm font-semibold bg-[#F0F9FF] text-[#0EA5E9] border border-[#BAE6FD]/70 transition-colors"
                  : "py-2.5 px-4 rounded-md text-sm font-medium text-[#64748B] hover:text-[#0F172A] transition-colors"
              }
            >
              Đăng ký
            </button>
          </div>

          {error && (
            <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form noValidate onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <>
                <div className="space-y-1.5">
                  <label className="block text-sm font-semibold text-[#0F172A]" htmlFor="fullname">
                    Họ và tên
                  </label>
                  <input
                    id="fullname"
                    type="text"
                    autoComplete="name"
                    value={displayName}
                    onChange={(e) => {
                      setDisplayName(e.target.value);
                      clearFieldError("displayName");
                    }}
                    aria-invalid={Boolean(fieldErrors.displayName)}
                    aria-describedby={fieldErrors.displayName ? "fullname-error" : undefined}
                    placeholder="Nguyễn Minh Anh"
                    className={`w-full h-11 px-3.5 rounded-lg bg-white border text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:ring-2 ${
                      fieldErrors.displayName
                        ? "border-red-500 focus:border-red-500 focus:ring-red-500/20"
                        : "border-[#E2E8F0] focus:border-[#0EA5E9] focus:ring-[#0EA5E9]/20"
                    }`}
                  />
                  <FieldError id="fullname-error" message={fieldErrors.displayName} />
                </div>

                <div className="space-y-1.5">
                  <label className="block text-sm font-semibold text-[#0F172A]">Vai trò</label>
                  <div className="grid grid-cols-2 gap-2.5">
                    <button
                      type="button"
                      onClick={() => {
                        setRole("TRAVELER");
                        clearFieldError("role");
                      }}
                      className={`rounded-lg border px-3 py-2.5 text-left text-xs transition-colors ${
                        role === "TRAVELER"
                          ? "border-[#0EA5E9] bg-[#F0F9FF] text-[#0C4A6E]"
                          : "border-[#E2E8F0] bg-white text-[#3E4850]"
                      }`}
                    >
                      <div className="font-bold">Du khách</div>
                      <div className="mt-0.5 text-[#64748B]">Tìm điểm đến và lên lịch trình</div>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setRole("TOUR_GUIDE");
                        clearFieldError("role");
                      }}
                      className={`rounded-lg border px-3 py-2.5 text-left text-xs transition-colors ${
                        role === "TOUR_GUIDE"
                          ? "border-[#EA580C] bg-[#FFF7ED] text-[#9A3412]"
                          : "border-[#E2E8F0] bg-white text-[#3E4850]"
                      }`}
                    >
                      <div className="font-bold">Thổ địa</div>
                      <div className="mt-0.5 text-[#64748B]">Chia sẻ trải nghiệm và lịch trình</div>
                    </button>
                  </div>
                  <FieldError id="role-error" message={fieldErrors.role} />
                </div>
              </>
            )}

            <div className="space-y-1.5">
              <label className="block text-sm font-semibold text-[#0F172A]" htmlFor="email">
                Email
              </label>
              <input
                id="email"
                type="text"
                inputMode="email"
                autoComplete="email"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  clearFieldError("email");
                }}
                aria-invalid={Boolean(fieldErrors.email)}
                aria-describedby={fieldErrors.email ? "email-error" : undefined}
                placeholder="minhanh@tripmind.vn"
                className={`w-full h-11 px-3.5 rounded-lg bg-white border text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:ring-2 ${
                  fieldErrors.email
                    ? "border-red-500 focus:border-red-500 focus:ring-red-500/20"
                    : "border-[#E2E8F0] focus:border-[#0EA5E9] focus:ring-[#0EA5E9]/20"
                }`}
              />
              <FieldError id="email-error" message={fieldErrors.email} />
            </div>

            <div className="space-y-1.5">
              <label className="block text-sm font-semibold text-[#0F172A]" htmlFor="password">
                Mật khẩu
              </label>
              <div className="relative">
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    clearFieldError("password");
                  }}
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby={fieldErrors.password ? "password-error" : undefined}
                  placeholder="••••••••"
                  className={`w-full h-11 pl-3.5 pr-11 rounded-lg bg-white border text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:ring-2 ${
                    fieldErrors.password
                      ? "border-red-500 focus:border-red-500 focus:ring-red-500/20"
                      : "border-[#E2E8F0] focus:border-[#0EA5E9] focus:ring-[#0EA5E9]/20"
                  }`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute inset-y-0 right-0 px-3.5 flex items-center text-[#64748B] hover:text-[#0F172A]"
                  aria-label="Hiện hoặc ẩn mật khẩu"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
              <FieldError id="password-error" message={fieldErrors.password} />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full h-11 px-4 rounded-lg bg-[#EA580C] hover:bg-[#C2410C] text-white text-sm font-semibold transition-colors focus:outline-none focus:ring-2 focus:ring-[#EA580C]/40 disabled:opacity-60"
            >
              {submitting
                ? "Đang xử lý..."
                : mode === "login"
                ? "Đăng nhập"
                : "Tạo tài khoản"}
            </button>
          </form>

          <p className="text-center text-xs text-[#64748B]">
            Tài khoản mẫu: <span className="font-mono-code">demo@tripmind.vn</span> /{" "}
            <span className="font-mono-code">guide@tripmind.vn</span> /{" "}
            <span className="font-mono-code">admin@tripmind.vn</span>
          </p>
        </div>
      </section>
    </div>
  );
}
