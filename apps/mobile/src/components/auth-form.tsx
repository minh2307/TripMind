import { Link, useRouter } from "expo-router";
import { useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text } from "react-native";

import { Button, Field, Notice, text } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { colors, space } from "@/lib/theme";
import { hasValidationErrors, validateEmail, validatePassword, validateRequiredText, type FieldErrors } from "@/lib/validation";

type FieldName = "name" | "email" | "password";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const { login, register } = useAuth();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<FieldErrors<FieldName>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const signingUp = mode === "register";

  async function submit() {
    const next: FieldErrors<FieldName> = {
      name: signingUp ? validateRequiredText(name, "tên hiển thị", { min: 2, max: 120 }) : undefined,
      email: validateEmail(email),
      // Existing accounts may predate today's rules, so sign-in only checks that something was typed.
      password: signingUp ? validatePassword(password) : password ? undefined : "Vui lòng nhập mật khẩu.",
    };
    setErrors(next);
    setFailure(null);
    if (hasValidationErrors(next)) return;
    setBusy(true);
    try {
      if (signingUp) await register({ email: email.trim(), password, display_name: name.trim() });
      else await login(email.trim(), password);
      // Both forms are modals opened from a screen that needs a session; closing returns there.
      if (router.canGoBack()) router.back();
      else router.replace("/");
    } catch (err) {
      setFailure(err instanceof ApiError ? err.message : "Không thực hiện được. Vui lòng thử lại.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={styles.flex}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Text style={text.title}>{signingUp ? "Tạo tài khoản TripMind" : "Chào mừng trở lại"}</Text>
        <Text style={text.muted}>
          {signingUp
            ? "Tài khoản dùng để lưu chuyến đi và hỏi trợ lý AI. Bạn vẫn xem được điểm đến mà không cần tài khoản."
            : "Đăng nhập để xem chuyến đi đã lưu và dùng trợ lý AI."}
        </Text>
        {failure ? <Notice tone="error">{failure}</Notice> : null}
        {signingUp ? (
          <Field label="Tên hiển thị" value={name} onChangeText={setName} error={errors.name} autoComplete="name" textContentType="name" maxLength={120} />
        ) : null}
        <Field
          label="Email"
          value={email}
          onChangeText={setEmail}
          error={errors.email}
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="email-address"
          autoComplete="email"
          textContentType="emailAddress"
          maxLength={254}
        />
        <Field
          label="Mật khẩu"
          value={password}
          onChangeText={setPassword}
          error={errors.password}
          hint={signingUp ? "Ít nhất 8 ký tự." : undefined}
          secureTextEntry
          autoCapitalize="none"
          autoComplete={signingUp ? "new-password" : "current-password"}
          textContentType={signingUp ? "newPassword" : "password"}
          maxLength={128}
          onSubmitEditing={() => void submit()}
        />
        <Button label={signingUp ? "Tạo tài khoản" : "Đăng nhập"} loading={busy} onPress={() => void submit()} />
        {signingUp ? (
          <Text style={text.muted}>
            Khi tạo tài khoản, bạn đồng ý với{" "}
            <Link href="/legal/terms" style={styles.link}>
              Điều khoản sử dụng
            </Link>{" "}
            và{" "}
            <Link href="/legal/privacy" style={styles.link}>
              Chính sách quyền riêng tư
            </Link>
            .
          </Text>
        ) : null}
        <Link href={signingUp ? "/login" : "/register"} replace style={[styles.link, styles.switch]}>
          {signingUp ? "Đã có tài khoản? Đăng nhập" : "Chưa có tài khoản? Tạo tài khoản"}
        </Link>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: space.xl, gap: space.lg },
  link: { color: colors.primary, textDecorationLine: "underline" },
  switch: { textAlign: "center", fontSize: 15, paddingVertical: space.md },
});
