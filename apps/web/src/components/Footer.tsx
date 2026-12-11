import Link from "next/link";

export function Footer() {
  return (
    <footer className="bg-surface-container-lowest border-t border-outline-variant">
      <div className="w-full max-w-7xl mx-auto px-4 md:px-8 py-10 grid grid-cols-1 md:grid-cols-4 gap-8">
        <div className="md:col-span-2 space-y-3">
          <div className="flex items-center gap-2">
            <span className="text-headline-sm font-headline-sm font-bold text-on-surface">
              TripMind
            </span>
          </div>
          <p className="font-body-sm text-body-sm text-on-surface-variant max-w-md">
            © 2026 TripMind. Nền tảng dữ liệu du lịch quốc gia &amp; lịch trình thổ địa. Non-OTA
            Affiliate.
          </p>
        </div>

        <div className="space-y-3">
          <h4 className="font-body-sm text-body-sm font-semibold text-on-surface">Nền tảng</h4>
          <ul className="space-y-2 font-body-sm text-body-sm">
            <li>
              <Link href="/" className="text-primary font-semibold transition-colors">
                Trang chủ
              </Link>
            </li>
            <li>
              <Link href="/explore" className="text-on-surface-variant hover:text-primary">
                Khám phá bản đồ
              </Link>
            </li>
            <li>
              <Link href="/trips" className="text-on-surface-variant hover:text-primary">
                Tuyến đi của tôi
              </Link>
            </li>
            <li>
              <Link href="/guide/studio" className="text-on-surface-variant hover:text-primary">
                Lịch trình thổ địa
              </Link>
            </li>
          </ul>
        </div>

        <div className="space-y-3">
          <h4 className="font-body-sm text-body-sm font-semibold text-on-surface">
            Dữ liệu &amp; Pháp lý
          </h4>
          <ul className="space-y-2 font-body-sm text-body-sm">
            <li>
              <Link href="/data-portal" className="text-on-surface-variant hover:text-primary">
                Dữ liệu 34 tỉnh
              </Link>
            </li>
            <li>
              <Link href="/explore" className="text-on-surface-variant hover:text-primary">
                Điều khoản Non-OTA
              </Link>
            </li>
            <li>
              <Link href="/login" className="text-on-surface-variant hover:text-primary">
                Bảo mật &amp; PII
              </Link>
            </li>
          </ul>
        </div>
      </div>
    </footer>
  );
}
