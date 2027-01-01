import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";

import { AuthProvider } from "@/lib/auth";
import { colors } from "@/lib/theme";

export default function RootLayout() {
  return (
    <AuthProvider>
      <StatusBar style="dark" />
      <Stack
        screenOptions={{
          headerTintColor: colors.primary,
          headerTitleStyle: { color: colors.text },
          headerBackButtonDisplayMode: "minimal",
          contentStyle: { backgroundColor: colors.background },
        }}
      >
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="login" options={{ title: "Đăng nhập", presentation: "modal" }} />
        <Stack.Screen name="register" options={{ title: "Tạo tài khoản", presentation: "modal" }} />
        <Stack.Screen name="destination/[id]" options={{ title: "Điểm đến" }} />
        <Stack.Screen name="trip/new" options={{ title: "Chuyến đi mới", presentation: "modal" }} />
        <Stack.Screen name="trip/[id]" options={{ title: "Chuyến đi" }} />
        <Stack.Screen name="planner" options={{ title: "Lập lịch trình bằng AI" }} />
        <Stack.Screen name="shared/[token]" options={{ title: "Chuyến đi được chia sẻ" }} />
        <Stack.Screen name="delete-account" options={{ title: "Xoá tài khoản" }} />
        <Stack.Screen name="legal/privacy" options={{ title: "Chính sách quyền riêng tư" }} />
        <Stack.Screen name="legal/terms" options={{ title: "Điều khoản sử dụng" }} />
      </Stack>
    </AuthProvider>
  );
}
