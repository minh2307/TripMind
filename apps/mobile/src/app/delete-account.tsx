import { useRouter } from "expo-router";
import { useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from "react-native";

import { Button, Card, Field, Notice, text } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { confirmDestructive } from "@/lib/confirm";
import { space } from "@/lib/theme";

const REMOVED = [
  "Hồ sơ: email, tên hiển thị và mật khẩu",
  "Mọi chuyến đi, điểm dừng, ghi chú và liên kết chia sẻ",
  "Dữ liệu ngân sách và chi tiêu nhóm của các chuyến đi đó",
  "Lịch sử hỏi đáp với trợ lý AI",
  "Bản lưu ngoại tuyến trên thiết bị này",
];

/** In-app account deletion, required by App Store guideline 5.1.1(v) and Google Play's User Data policy. */
export default function DeleteAccountScreen() {
  const router = useRouter();
  const { user, deleteAccount } = useAuth();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  async function submit() {
    if (!password) {
      setError("Nhập mật khẩu để xác nhận.");
      return;
    }
    if (!(await confirmDestructive("Xoá tài khoản vĩnh viễn?", "Toàn bộ dữ liệu của bạn sẽ bị xoá và không khôi phục được.", "Xoá tài khoản"))) return;
    setBusy(true);
    setError(null);
    try {
      await deleteAccount(password);
      setDone(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Chưa xoá được tài khoản. Vui lòng thử lại.");
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <View style={styles.content}>
        <Notice tone="success">Tài khoản và dữ liệu của bạn đã được xoá.</Notice>
        <Button label="Về trang Khám phá" onPress={() => router.replace("/")} />
      </View>
    );
  }

  if (!user) {
    return (
      <View style={styles.content}>
        <Notice>Đăng nhập vào tài khoản bạn muốn xoá.</Notice>
        <Button label="Đăng nhập" onPress={() => router.push("/login")} />
      </View>
    );
  }

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={styles.flex}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Text style={text.body}>
          Bạn sắp xoá vĩnh viễn tài khoản <Text style={text.strong}>{user.email}</Text>. Những dữ liệu sau bị xoá ngay và không khôi phục được:
        </Text>
        <Card>
          {REMOVED.map((line) => (
            <Text key={line} style={text.body}>
              • {line}
            </Text>
          ))}
        </Card>
        <Text style={text.muted}>Số liệu thống kê không còn gắn với danh tính của bạn có thể được giữ lại.</Text>
        <Field
          label="Mật khẩu hiện tại"
          value={password}
          onChangeText={setPassword}
          secureTextEntry
          autoCapitalize="none"
          autoComplete="current-password"
          textContentType="password"
          maxLength={128}
          error={error ?? undefined}
        />
        <Button label="Xoá tài khoản vĩnh viễn" variant="danger" icon="trash-outline" loading={busy} onPress={() => void submit()} />
        <Button label="Giữ tài khoản" variant="ghost" onPress={() => router.back()} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: space.lg, gap: space.lg },
});
