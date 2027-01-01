import type { Metadata } from "next";
import { LegalDocument } from "@/components/LegalDocument";
import { PRIVACY_SECTIONS } from "@/lib/legal";

export const metadata: Metadata = { title: "Chính sách quyền riêng tư — TripMind AI" };

export default function PrivacyPage() {
  return (
    <LegalDocument
      title="Chính sách quyền riêng tư"
      intro="Chính sách này áp dụng cho ứng dụng TripMind AI trên iOS, Android và trang web TripMind. Nó cho biết chúng tôi thu thập dữ liệu nào, dùng để làm gì và bạn kiểm soát dữ liệu của mình ra sao."
      sections={PRIVACY_SECTIONS}
    />
  );
}
