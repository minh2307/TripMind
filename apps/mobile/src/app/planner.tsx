import { useRouter } from "expo-router";
import { useMemo, useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from "react-native";

import { AiGate } from "@/components/ai-gate";
import { DateField } from "@/components/date-field";
import { MapPanel } from "@/components/map-panel";
import { Button, Card, Chip, Field, Notice, SectionTitle, text } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { CATEGORY_LABELS, TRANSPORT_MODES, dateFromToday, formatDuration, formatTransportMode, getDateForDayNumber } from "@/lib/format";
import { space } from "@/lib/theme";
import type { AiPlanResult } from "@/lib/types";
import { validateRequiredText } from "@/lib/validation";

const DAY_OPTIONS = [1, 2, 3, 4, 5];

export default function PlannerScreen() {
  return (
    <AiGate>
      <Planner />
    </AiGate>
  );
}

function Planner() {
  const router = useRouter();
  const [prompt, setPrompt] = useState("");
  const [mode, setMode] = useState<(typeof TRANSPORT_MODES)[number]>("CAR");
  const [days, setDays] = useState(1);
  const [plan, setPlan] = useState<AiPlanResult | null>(null);
  const [planning, setPlanning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [startDate, setStartDate] = useState(dateFromToday(7));
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const points = useMemo(
    () =>
      (plan?.stops ?? []).map((stop, index) => ({
        id: stop.destination_id,
        label: stop.canonical_name,
        day: stop.day_number,
        latitude: stop.latitude,
        longitude: stop.longitude,
        order: index + 1,
      })),
    [plan],
  );

  async function makePlan() {
    const problem = validateRequiredText(prompt, "yêu cầu", { min: 5, max: 500 });
    setError(problem ?? null);
    if (problem) return;
    setPlanning(true);
    setPlan(null);
    setSaveError(null);
    try {
      const res = await apiFetch<AiPlanResult>("/api/v1/demo/agent/plan", {
        method: "POST",
        timeoutMs: 90_000,
        body: { prompt: prompt.trim(), transport_mode: mode, num_days: days },
      });
      setPlan(res);
      if (!title) setTitle(prompt.trim().slice(0, 80));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Chưa lập được lịch trình. Vui lòng thử lại.");
    } finally {
      setPlanning(false);
    }
  }

  async function savePlan() {
    if (!plan?.stops.length || saving) return;
    const problem = validateRequiredText(title, "tên chuyến đi", { min: 2, max: 200 });
    setSaveError(problem ?? null);
    if (problem) return;
    setSaving(true);
    try {
      const trip = await apiFetch<{ id: string }>("/api/v1/trips", {
        method: "POST",
        timeoutMs: 45_000,
        body: {
          title: title.trim(),
          start_date: startDate,
          end_date: getDateForDayNumber(startDate, plan.num_days ?? 1),
          transport_mode: plan.transport_mode,
          stops: plan.stops.map((stop, index) => ({
            destination_id: stop.destination_id,
            day_number: stop.day_number ?? 1,
            stop_order: index + 1,
            planned_time: stop.planned_time ?? null,
            duration_minutes: stop.duration_minutes ?? 60,
          })),
        },
      });
      router.replace({ pathname: "/trip/[id]", params: { id: trip.id } });
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.message : "Không lưu được chuyến đi.");
      setSaving(false);
    }
  }

  const warnings = plan?.feasibility?.warnings ?? [];

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} keyboardVerticalOffset={90} style={styles.flex}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Notice>Lịch trình do AI gợi ý từ dữ liệu điểm đến của TripMind và có thể chưa chính xác. Hãy kiểm tra lại trước khi đi.</Notice>
        <Field
          label="Bạn muốn đi đâu, làm gì?"
          placeholder="Ví dụ: Đà Nẵng – Hội An 2 ngày, thích biển và ẩm thực"
          value={prompt}
          onChangeText={setPrompt}
          multiline
          maxLength={500}
          error={error ?? undefined}
        />
        <Text style={text.strong}>Số ngày</Text>
        <View style={styles.wrap}>
          {DAY_OPTIONS.map((value) => (
            <Chip key={value} label={`${value} ngày`} selected={days === value} onPress={() => setDays(value)} />
          ))}
        </View>
        <Text style={text.strong}>Phương tiện</Text>
        <View style={styles.wrap}>
          {TRANSPORT_MODES.map((value) => (
            <Chip key={value} label={formatTransportMode(value)} selected={mode === value} onPress={() => setMode(value)} />
          ))}
        </View>
        <Button label={planning ? "Đang lập lịch trình..." : "Lập lịch trình"} icon="sparkles-outline" loading={planning} onPress={() => void makePlan()} />

        {plan && plan.stops.length === 0 ? (
          <Notice tone="warning">Chưa tìm được điểm đến phù hợp với yêu cầu. Hãy nêu rõ tỉnh, thành phố hoặc loại địa điểm.</Notice>
        ) : null}

        {plan && plan.stops.length > 0 ? (
          <>
            <SectionTitle>Lịch trình gợi ý</SectionTitle>
            <MapPanel points={points} connect height={220} />
            {warnings.length > 0 ? <Notice tone="warning">{warnings.join("\n")}</Notice> : null}
            {plan.stops.map((stop, index) => (
              <Card key={`${stop.destination_id}-${index}`}>
                <Text style={text.muted}>
                  Ngày {stop.day_number ?? 1}
                  {stop.planned_time ? ` · ${stop.planned_time}` : ""}
                </Text>
                <Text style={text.strong}>
                  {index + 1}. {stop.canonical_name}
                </Text>
                <Text style={text.muted}>
                  {CATEGORY_LABELS[stop.category] ?? "Điểm đến"} · {formatDuration(stop.duration_minutes ?? 60)}
                </Text>
              </Card>
            ))}

            <SectionTitle>Lưu thành chuyến đi</SectionTitle>
            <Card>
              {saveError ? <Notice tone="error">{saveError}</Notice> : null}
              <Field label="Tên chuyến đi" value={title} onChangeText={setTitle} maxLength={200} />
              <DateField label="Ngày bắt đầu" value={startDate} onChange={setStartDate} />
              <Button label="Lưu chuyến đi" icon="save-outline" loading={saving} onPress={() => void savePlan()} />
            </Card>
          </>
        ) : null}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: space.lg, gap: space.md, paddingBottom: space.xxl },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
});
