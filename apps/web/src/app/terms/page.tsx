import type { Metadata } from "next";
import { LegalDocument } from "@/components/LegalDocument";
import { TERMS_SECTIONS } from "@/lib/legal";

export const metadata: Metadata = { title: "Điều khoản sử dụng — TripMind AI" };

export default function TermsPage() {
  return (
    <LegalDocument
      title="Điều khoản sử dụng"
      intro="Khi dùng ứng dụng hoặc trang web TripMind AI, bạn đồng ý với các điều khoản dưới đây."
      sections={TERMS_SECTIONS}
    />
  );
}
