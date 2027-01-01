"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { FieldError } from "@/components/FieldError";
import { Footer } from "@/components/Footer";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const SUPPORT_EMAIL = process.env.NEXT_PUBLIC_SUPPORT_EMAIL ?? "";
const SELF_SERVICE_ROLES = ["TRAVELER", "TOUR_GUIDE", "DEMO_USER"];

const DELETED_ITEMS = [
  "Hồ sơ: email, tên hiển thị và mật khẩu",
  "Mọi chuyến đi, điểm dừng, ghi chú và liên kết chia sẻ",
  "Dữ liệu ngân sách và chi tiêu nhóm của các chuyến đi đó",
  "Lịch sử hỏi đáp với trợ lý AI",
];

/** Public account-deletion page. Google Play requires a web address that works without the app. */
export default function DeleteAccountPage() {
  const { user, loading, logout } = useAuth();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!password) {
      setError("Vui lòng nhập mật khẩu hiện tại.");
      return;
    }
    if (!window.confirm("Xoá tài khoản vĩnh viễn? Toàn bộ dữ liệu của bạn sẽ bị xoá và không khôi phục được.")) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch<void>("/api/v1/auth/me", { method: "DELETE", body: JSON.stringify({ password }) });
      setDone(true);
      setPassword("");
      // The session was revoked with the account; this clears the token and offline copies in this browser.
      await logout().catch(() => undefined);
    } catch (err) {
      if (err instanceof ApiError && err.errorCode === "PASSWORD_CONFIRMATION_FAILED") {
        setError("Mật khẩu không đúng. Tài khoản chưa bị xoá.");
      } else if (err instanceof ApiError && err.errorCode === "ACCOUNT_DELETION_NOT_SELF_SERVICE") {
        setError("Tài khoản quản trị không tự xoá được. Hãy liên hệ hỗ trợ.");
      } else {
        setError("Chưa xoá được tài khoản. Vui lòng thử lại.");
      }
    } finally {
      setBusy(false);
    }
  }

  const selfService = user ? SELF_SERVICE_ROLES.includes(user.role) : false;

  return (
    <>
      <div className="mx-auto max-w-2xl px-5 py-10 md:py-14 text-[#0F172A]">
        <h1 className="text-3xl font-extrabold tracking-tight">Xoá tài khoản TripMind AI</h1>

        {done ? (
          <p role="status" className="mt-6 rounded-2xl bg-green-50 px-4 py-3 text-base font-medium text-green-800">
            Tài khoản và dữ liệu của bạn đã được xoá.
          </p>
        ) : (
          <>
            <p className="mt-4 text-base leading-7">
              Bạn có thể xoá tài khoản ngay tại trang này, hoặc trong ứng dụng tại Tài khoản › Xoá tài khoản. Những dữ
              liệu sau bị xoá ngay và không khôi phục được:
            </p>
            <ul className="mt-4 list-disc space-y-2 pl-6 text-base leading-7 text-slate-700">
              {DELETED_ITEMS.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
            <p className="mt-4 text-sm leading-6 text-slate-500">
              Số liệu thống kê không còn gắn với danh tính của bạn có thể được giữ lại. Bản sao lưu hệ thống có thể còn
              chứa dữ liệu cho tới khi được ghi đè theo chu kỳ sao lưu. Xem thêm tại{" "}
              <Link className="font-semibold text-[#006591] underline" href="/privacy">
                Chính sách quyền riêng tư
              </Link>
              .
            </p>

            {loading ? (
              <p className="mt-8 text-sm text-slate-500">Đang kiểm tra phiên đăng nhập...</p>
            ) : !user ? (
              <div className="mt-8 rounded-2xl border border-slate-200 bg-white p-5">
                <p className="text-base leading-7">Hãy đăng nhập vào tài khoản cần xoá, rồi mở lại trang này.</p>
                <Link
                  href="/login"
                  className="mt-4 inline-flex min-h-[44px] items-center rounded-xl bg-[#006591] px-5 text-sm font-bold text-white"
                >
                  Đăng nhập
                </Link>
              </div>
            ) : !selfService ? (
              <p role="alert" className="mt-8 rounded-2xl bg-amber-50 px-4 py-3 text-base text-amber-900">
                Tài khoản quản trị không tự xoá được. Hãy liên hệ hỗ trợ.
              </p>
            ) : (
              <form onSubmit={submit} noValidate className="mt-8 rounded-2xl border border-slate-200 bg-white p-5">
                <p className="text-base">
                  Tài khoản sẽ bị xoá: <strong>{user.email}</strong>
                </p>
                <label htmlFor="delete-password" className="mt-4 block text-sm font-semibold">
                  Mật khẩu hiện tại
                </label>
                <input
                  id="delete-password"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? "delete-password-error" : undefined}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-4 py-3 text-base"
                />
                <FieldError id="delete-password-error" message={error} />
                <button
                  type="submit"
                  disabled={busy}
                  className="mt-4 inline-flex min-h-[44px] items-center rounded-xl bg-red-700 px-5 text-sm font-bold text-white disabled:opacity-60"
                >
                  {busy ? "Đang xoá..." : "Xoá tài khoản vĩnh viễn"}
                </button>
              </form>
            )}

            {SUPPORT_EMAIL ? (
              <p className="mt-6 text-sm leading-6 text-slate-600">
                Không đăng nhập được? Gửi yêu cầu xoá từ email đã đăng ký tới{" "}
                <a className="font-semibold text-[#006591] underline" href={`mailto:${SUPPORT_EMAIL}`}>
                  {SUPPORT_EMAIL}
                </a>
                .
              </p>
            ) : null}
          </>
        )}
      </div>
      <Footer />
    </>
  );
}
