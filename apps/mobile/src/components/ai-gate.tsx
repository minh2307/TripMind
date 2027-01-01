import { useRouter } from "expo-router";
import type { ReactNode } from "react";
import { ScrollView, StyleSheet, Text } from "react-native";

import { Button, Card, EmptyState, Loading, text } from "@/components/ui";
import { setAiConsent, useAiConsent } from "@/lib/ai-consent";
import { useAuth } from "@/lib/auth";
import { AI_PROVIDER_NAME } from "@/lib/config";
import { colors, space } from "@/lib/theme";

/**
 * Nothing typed by the traveler reaches the AI provider until they are signed in and have
 * agreed to the disclosure below (App Store guideline 5.1.2(i)).
 */
export function AiGate({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { user, loading } = useAuth();
  const consent = useAiConsent();

  if (loading || consent === "loading") return <Loading />;

  if (!user) {
    return (
      <EmptyState
        icon="sparkles-outline"
        title="Đăng nhập để dùng trợ lý AI"
        body="Trợ lý trả lời câu hỏi du lịch và lập lịch trình dựa trên dữ liệu điểm đến của TripMind. Bạn vẫn có thể xem điểm đến ở tab Khám phá mà không cần tài khoản."
        action={<Button label="Đăng nhập" onPress={() => router.push("/login")} />}
      />
    );
  }

  if (consent !== "granted") {
    const provider = AI_PROVIDER_NAME || "nhà cung cấp mô hình AI mà TripMind sử dụng";
    return (
      <ScrollView contentContainerStyle={styles.content}>
        <Card>
          <Text accessibilityRole="header" style={text.title}>
            Trước khi bạn hỏi trợ lý AI
          </Text>
          <Text style={text.body}>
            Để tạo câu trả lời, nội dung câu hỏi và yêu cầu lập lịch trình của bạn sẽ được gửi tới máy chủ TripMind và chuyển cho{" "}
            <Text style={text.strong}>{provider}</Text>, một bên thứ ba cung cấp mô hình AI.
          </Text>
          <Text style={text.body}>• Chỉ nội dung bạn gõ được gửi đi. Email, tên và mật khẩu của bạn không được gửi kèm.</Text>
          <Text style={text.body}>• Đừng nhập thông tin nhạy cảm như số giấy tờ, số thẻ hay mật khẩu vào câu hỏi.</Text>
          <Text style={text.body}>• Bạn có thể thu hồi đồng ý bất cứ lúc nào tại Tài khoản › Quyền riêng tư.</Text>
          <Text style={styles.link} accessibilityRole="link" onPress={() => router.push("/legal/privacy")}>
            Đọc Chính sách quyền riêng tư
          </Text>
          <Button label="Đồng ý và tiếp tục" onPress={() => void setAiConsent(true)} />
          <Button label="Không, cảm ơn" variant="ghost" onPress={() => router.navigate("/")} />
        </Card>
      </ScrollView>
    );
  }

  return <>{children}</>;
}

const styles = StyleSheet.create({
  content: { padding: space.lg },
  link: { color: colors.primary, textDecorationLine: "underline", fontSize: 15, paddingVertical: space.sm },
});
