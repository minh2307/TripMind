import { Stack, useRouter } from "expo-router";

import { Button, EmptyState } from "@/components/ui";

export default function NotFoundScreen() {
  const router = useRouter();
  return (
    <>
      <Stack.Screen options={{ title: "Không tìm thấy" }} />
      <EmptyState
        icon="help-circle-outline"
        title="Trang này không tồn tại"
        body="Liên kết có thể đã cũ."
        action={<Button label="Về trang Khám phá" onPress={() => router.replace("/")} />}
      />
    </>
  );
}
