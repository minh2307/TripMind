import { Suspense } from "react";
import { AuthSplitScreen } from "@/components/AuthSplitScreen";

export default function RegisterPage() {
  return (
    <Suspense fallback={<div className="p-10 text-center text-sm">Đang tải...</div>}>
      <AuthSplitScreen initialMode="register" />
    </Suspense>
  );
}
