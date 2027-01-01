import { LegalPage } from "@/components/legal-page";
import { PRIVACY_SECTIONS } from "@/lib/legal";

export default function PrivacyScreen() {
  return (
    <LegalPage
      intro="Chính sách này giải thích TripMind AI thu thập dữ liệu nào, dùng để làm gì và bạn kiểm soát dữ liệu của mình ra sao."
      sections={PRIVACY_SECTIONS}
    />
  );
}
