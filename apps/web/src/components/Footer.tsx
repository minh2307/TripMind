import Link from "next/link";

export function Footer() {
  return (
    <div className="bg-[#F8FAFC] px-4 md:px-8 pb-6 pt-2">
      <footer className="max-w-7xl mx-auto rounded-[28px] bg-[#0F172A] text-white px-6 md:px-10 py-6">
        <div className="flex flex-col lg:flex-row items-start lg:items-center justify-between gap-6">
          <div className="space-y-1.5">
            <Link href="/" className="flex items-center gap-2">
              <div className="flex items-center justify-center w-7 h-7 rounded-full bg-[#0EA5E9] text-white">
                <svg
                  fill="none"
                  height="14"
                  stroke="currentColor"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth="2"
                  viewBox="0 0 24 24"
                  width="14"
                >
                  <circle cx="12" cy="12" r="10" />
                  <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
                </svg>
              </div>
              <span className="text-base font-extrabold tracking-tight text-white">TripMind</span>
            </Link>
            <p className="text-xs text-white/75">
              Trợ lý AI du lịch Việt Nam chuẩn xác từ dữ liệu bản địa.
            </p>
          </div>

          <nav className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs font-medium text-white/85">
            <Link href="/" className="hover:text-[#0EA5E9] transition-colors">
              Hỏi AI
            </Link>
            <Link href="/explore" className="hover:text-[#0EA5E9] transition-colors">
              Khám phá bản đồ
            </Link>
            <Link href="/trips" className="hover:text-[#0EA5E9] transition-colors">
              Tuyến đi của tôi
            </Link>
            <Link href="/guide/studio" className="hover:text-[#0EA5E9] transition-colors">
              Hướng dẫn viên
            </Link>
            <Link href="/privacy" className="hover:text-[#0EA5E9] transition-colors">
              Quyền riêng tư
            </Link>
            <Link href="/terms" className="hover:text-[#0EA5E9] transition-colors">
              Điều khoản
            </Link>
          </nav>

          <div className="text-xs text-white/60 shrink-0">© 2026 TripMind AI</div>
        </div>
      </footer>
    </div>
  );
}
