import { useRouter } from "expo-router";
import { useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from "react-native";

import { DateField } from "@/components/date-field";
import { Button, Chip, Field, Notice, text } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { TRANSPORT_MODES, dateFromToday, formatTransportMode } from "@/lib/format";
import { space } from "@/lib/theme";
import { validateDateRange, validateRequiredText } from "@/lib/validation";

export default function NewTripScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const [title, setTitle] = useState("");
  const [startDate, setStartDate] = useState(dateFromToday(7));
  const [endDate, setEndDate] = useState(dateFromToday(8));
  const [mode, setMode] = useState<(typeof TRANSPORT_MODES)[number]>("CAR");
  const [errors, setErrors] = useState<{ title?: string; startDate?: string; endDate?: string }>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function create() {
    const next = { title: validateRequiredText(title, "tên chuyến đi", { min: 2, max: 200 }), ...validateDateRange(startDate, endDate) };
    setErrors(next);
    setFailure(null);
    if (next.title || next.startDate || next.endDate) return;
    setBusy(true);
    try {
      const created = await apiFetch<{ id: string }>("/api/v1/trips", {
        method: "POST",
        body: { title: title.trim(), start_date: startDate, end_date: endDate, transport_mode: mode },
      });
      router.replace({ pathname: "/trip/[id]", params: { id: created.id } });
    } catch (err) {
      setFailure(err instanceof ApiError ? err.message : "Không tạo được chuyến đi.");
      setBusy(false);
    }
  }

  if (!user) {
    return (
      <View style={styles.content}>
        <Notice>Đăng nhập để tạo chuyến đi.</Notice>
        <Button label="Đăng nhập" onPress={() => router.replace("/login")} />
      </View>
    );
  }

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={styles.flex}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        {failure ? <Notice tone="error">{failure}</Notice> : null}
        <Field label="Tên chuyến đi" placeholder="Ví dụ: Đà Nẵng – Hội An 3 ngày" value={title} onChangeText={setTitle} error={errors.title} maxLength={200} />
        <View style={styles.dates}>
          <DateField label="Ngày bắt đầu" value={startDate} onChange={setStartDate} error={errors.startDate} />
          <DateField label="Ngày kết thúc" value={endDate} onChange={setEndDate} error={errors.endDate} />
        </View>
        <Text style={text.strong}>Phương tiện</Text>
        <View style={styles.modes}>
          {TRANSPORT_MODES.map((value) => (
            <Chip key={value} label={formatTransportMode(value)} selected={mode === value} onPress={() => setMode(value)} />
          ))}
        </View>
        <Button label="Tạo chuyến đi" loading={busy} onPress={() => void create()} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: space.lg, gap: space.lg },
  dates: { flexDirection: "row", gap: space.md },
  modes: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
});
