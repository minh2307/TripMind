import { LegalPage } from "@/components/legal-page";
import { TERMS_SECTIONS } from "@/lib/legal";

export default function TermsScreen() {
  return <LegalPage intro="Khi dùng TripMind AI, bạn đồng ý với các điều khoản dưới đây." sections={TERMS_SECTIONS} />;
}
