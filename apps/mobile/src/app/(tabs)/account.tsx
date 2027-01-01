import Constants from "expo-constants";
import * as Linking from "expo-linking";
import { useRouter } from "expo-router";
import { useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";

import { Button, Card, Field, Loading, Row, SectionTitle, text } from "@/components/ui";
import { setAiConsent, useAiConsent } from "@/lib/ai-consent";
import { useAuth } from "@/lib/auth";
import { SUPPORT_EMAIL } from "@/lib/config";
import { confirmDestructive } from "@/lib/confirm";
import { colors, radius, space } from "@/lib/theme";

/** Accepts a pasted share link or a bare token. */
function shareTokenFrom(input: string): string | null {
  const match = /(?:\/shared\/)?([A-Za-z0-9_-]{16,})\/?$/.exec(input.trim());
  return match ? match[1] : null;
}

export default function AccountScreen() {
  const router = useRouter();
  const { user, loading, logout } = useAuth();
  const consent = useAiConsent();
  const [signingOut, setSigningOut] = useState(false);

  if (loading) return <Loading />;

  async function signOut() {
    if (!(await confirmDestructive("Đăng xuất?", "Bản lưu ngoại tuyến của chuyến đi trên máy này sẽ bị xoá.", "Đăng xuất"))) return;
    setSigningOut(true);
    await logout();
    setSigningOut(false);
  }

  return (
    <ScrollView contentContainerStyle={styles.content}>
      {user ? (
        <Card>
          <Text style={text.title}>{user.display_name}</Text>
          <Text style={text.muted}>{user.email}</Text>
        </Card>
      ) : (
        <Card>
          <Text style={text.strong}>Bạn chưa đăng nhập</Text>
          <Text style={text.muted}>Đăng nhập để lưu chuyến đi và dùng trợ lý AI. Xem điểm đến thì không cần tài khoản.</Text>
          <Button label="Đăng nhập" onPress={() => router.push("/login")} />
          <Button label="Tạo tài khoản" variant="secondary" onPress={() => router.push("/register")} />
        </Card>
      )}

      <SectionTitle>Chuyến đi được chia sẻ</SectionTitle>
      <OpenSharedTrip onOpen={(token) => router.push({ pathname: "/shared/[token]", params: { token } })} />

      <SectionTitle>Quyền riêng tư</SectionTitle>
      <View style={styles.group}>
        <Row icon="shield-checkmark-outline" label="Chính sách quyền riêng tư" onPress={() => router.push("/legal/privacy")} />
        <Row icon="document-text-outline" label="Điều khoản sử dụng" onPress={() => router.push("/legal/terms")} />
        {consent === "granted" ? (
          <Row
            icon="sparkles-outline"
            label="Gửi câu hỏi cho nhà cung cấp AI"
            value="Đã đồng ý · Thu hồi"
            onPress={() => void setAiConsent(false)}
          />
        ) : (
          <Row icon="sparkles-outline" label="Gửi câu hỏi cho nhà cung cấp AI" value="Chưa đồng ý" />
        )}
      </View>
      {consent !== "granted" ? (
        <Text style={text.muted}>Ứng dụng sẽ hỏi bạn trước lần đầu gửi câu hỏi tới trợ lý AI.</Text>
      ) : null}

      <SectionTitle>Hỗ trợ</SectionTitle>
      <View style={styles.group}>
        {SUPPORT_EMAIL ? (
          <Row icon="mail-outline" label="Liên hệ hỗ trợ" value={SUPPORT_EMAIL} onPress={() => void Linking.openURL(`mailto:${SUPPORT_EMAIL}`)} />
        ) : null}
        <Row icon="information-circle-outline" label="Phiên bản" value={Constants.expoConfig?.version ?? "1.0.0"} />
      </View>

      {user ? (
        <>
          <SectionTitle>Tài khoản</SectionTitle>
          <View style={styles.group}>
            <Row icon="log-out-outline" label={signingOut ? "Đang đăng xuất..." : "Đăng xuất"} onPress={() => void signOut()} />
            <Row icon="trash-outline" label="Xoá tài khoản" danger onPress={() => router.push("/delete-account")} />
          </View>
        </>
      ) : null}
    </ScrollView>
  );
}

function OpenSharedTrip({ onOpen }: { onOpen: (token: string) => void }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <Card>
      <Field
        label="Dán liên kết chia sẻ"
        placeholder="https://.../shared/..."
        value={value}
        onChangeText={setValue}
        autoCapitalize="none"
        autoCorrect={false}
        error={error ?? undefined}
      />
      <Button
        label="Mở chuyến đi"
        variant="secondary"
        onPress={() => {
          const token = shareTokenFrom(value);
          if (!token) {
            setError("Liên kết chia sẻ không hợp lệ.");
            return;
          }
          setError(null);
          onOpen(token);
        }}
      />
    </Card>
  );
}

const styles = StyleSheet.create({
  content: { padding: space.lg, gap: space.md, paddingBottom: space.xxl },
  group: { borderRadius: radius.lg, overflow: "hidden", borderWidth: 1, borderColor: colors.border, gap: StyleSheet.hairlineWidth, backgroundColor: colors.border },
});
