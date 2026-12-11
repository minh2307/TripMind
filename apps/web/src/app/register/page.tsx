"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { ShieldAlert, UserPlus } from "lucide-react";
import { ApiError } from "@/lib/api";
import { getDefaultRouteForRole, useAuth } from "@/lib/auth";

export default function RegisterPage() {
  const router = useRouter();
  const { register } = useAuth();
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"TRAVELER" | "TOUR_GUIDE">("TRAVELER");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = await register({
        email,
        password,
        display_name: displayName,
        role,
      });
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

  return (
    <div className="mx-auto max-w-md py-10">
      <div className="rounded-2xl border border-brand-border bg-white p-8 shadow-sm">
        <div className="flex items-center gap-2 text-brand-accent">
          <UserPlus className="h-5 w-5" />
          <span className="font-mono-code text-xs font-semibold uppercase tracking-wider">
            Create Account
          </span>
        </div>
        <h1 className="mt-2 text-2xl font-bold text-brand-ink">Đăng ký TripMind AI</h1>
        <p className="mt-1 text-sm text-slate-600">
          Chọn vai trò Du khách hoặc Hướng dẫn viên Thổ địa.
        </p>

        {error && (
          <div className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-700">Họ tên hiển thị</label>
            <input
              type="text"
              required
              minLength={2}
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="Nguyễn Minh Anh"
              className="mt-1 w-full rounded-lg border border-brand-border px-3 py-2 text-sm focus:border-brand-primary focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-slate-700">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="minhanh@example.vn"
              className="mt-1 w-full rounded-lg border border-brand-border px-3 py-2 text-sm focus:border-brand-primary focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-slate-700">Mật khẩu (tối thiểu 8 ký tự)</label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="mt-1 w-full rounded-lg border border-brand-border px-3 py-2 text-sm focus:border-brand-primary focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-slate-700">Vai trò</label>
            <div className="mt-1.5 grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setRole("TRAVELER")}
                className={`rounded-xl border px-3 py-2.5 text-left text-xs transition-colors ${
                  role === "TRAVELER"
                    ? "border-brand-primary bg-sky-50 text-brand-deep"
                    : "border-brand-border bg-white text-slate-700"
                }`}
              >
                <div className="font-bold">Du khách (TRAVELER)</div>
                <div className="mt-0.5 text-slate-500">Tạo tuyến đi, AI RAG</div>
              </button>
              <button
                type="button"
                onClick={() => setRole("TOUR_GUIDE")}
                className={`rounded-xl border px-3 py-2.5 text-left text-xs transition-colors ${
                  role === "TOUR_GUIDE"
                    ? "border-brand-accent bg-orange-50 text-orange-900"
                    : "border-brand-border bg-white text-slate-700"
                }`}
              >
                <div className="font-bold">HDV (TOUR_GUIDE)</div>
                <div className="mt-0.5 text-slate-500">Guide Studio & Affiliate</div>
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-xl bg-brand-accent px-4 py-2.5 text-sm font-semibold text-white hover:bg-orange-700 disabled:opacity-60"
          >
            {submitting ? "Đang tạo tài khoản..." : "Đăng ký"}
          </button>
        </form>

        <p className="mt-5 text-center text-sm text-slate-600">
          Đã có tài khoản?{" "}
          <Link href="/login" className="font-semibold text-brand-primary hover:underline">
            Đăng nhập
          </Link>
        </p>
      </div>
    </div>
  );
}
