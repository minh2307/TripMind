import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View } from "react-native";

import { Directions } from "@/components/directions";
import { MapPanel } from "@/components/map-panel";
import { Button, Card, Chip, Field, Loading, Notice, SectionTitle, text } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { randomUuid } from "@/lib/confirm";
import { CATEGORY_LABELS, formatOpeningHours, formatTicketPrice } from "@/lib/format";
import { space } from "@/lib/theme";
import type { DestinationItem, TripDetail, TripRow } from "@/lib/types";

const ISSUES = [
  { value: "WRONG_HOURS", label: "Sai giờ mở cửa" },
  { value: "WRONG_PRICE", label: "Sai giá vé" },
  { value: "CLOSED_PERMANENTLY", label: "Đã đóng cửa" },
  { value: "WRONG_COORDINATES", label: "Sai vị trí" },
] as const;

export default function DestinationScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { user } = useAuth();

  const [place, setPlace] = useState<DestinationItem | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [trips, setTrips] = useState<TripRow[] | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  const [addNotice, setAddNotice] = useState<{ tone: "success" | "error"; message: string } | null>(null);

  const [reporting, setReporting] = useState(false);
  const [issue, setIssue] = useState<string>(ISSUES[0].value);
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [reportNotice, setReportNotice] = useState<{ tone: "success" | "error"; message: string } | null>(null);
  // One key per distinct report, so a retry after a timeout is not counted twice.
  const attempt = useRef<{ payload: string; key: string } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setPlace(await apiFetch<DestinationItem>(`/api/v1/destinations/${encodeURIComponent(id)}`));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không tải được điểm đến.");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  const points = useMemo(
    () => (place ? [{ id: place.destination_id, label: place.canonical_name, latitude: place.latitude, longitude: place.longitude }] : []),
    [place],
  );

  async function chooseTrip() {
    setAddNotice(null);
    if (!user) {
      router.push("/login");
      return;
    }
    try {
      setTrips((await apiFetch<{ items: TripRow[] }>("/api/v1/trips")).items ?? []);
    } catch (err) {
      setAddNotice({ tone: "error", message: err instanceof ApiError ? err.message : "Không tải được chuyến đi." });
    }
  }

  async function addTo(trip: TripRow) {
    if (!place || adding) return;
    setAdding(trip.id);
    setAddNotice(null);
    try {
      const detail = await apiFetch<TripDetail>(`/api/v1/trips/${trip.id}`);
      const existing = detail.stops ?? [];
      const lastDay = Math.max(1, ...existing.map((stop) => stop.day_number || 1));
      await apiFetch(`/api/v1/trips/${trip.id}/stops`, {
        method: "PUT",
        timeoutMs: 45_000,
        body: {
          stops: [
            ...existing.map((stop, index) => ({
              destination_id: stop.destination_id,
              day_number: stop.day_number || 1,
              stop_order: index + 1,
              planned_time: stop.planned_time ?? null,
              duration_minutes: stop.duration_minutes || 60,
              note: stop.note ?? null,
            })),
            { destination_id: place.destination_id, day_number: lastDay, stop_order: existing.length + 1, planned_time: null, duration_minutes: 60, note: null },
          ],
        },
      });
      setTrips(null);
      setAddNotice({ tone: "success", message: `Đã thêm vào “${trip.title}”.` });
    } catch (err) {
      setAddNotice({ tone: "error", message: err instanceof ApiError ? err.message : "Không thêm được vào chuyến đi." });
    } finally {
      setAdding(null);
    }
  }

  async function sendReport() {
    if (!user) {
      router.push("/login");
      return;
    }
    const payload = JSON.stringify({ issue_type: issue, note: note.trim() || null });
    if (attempt.current?.payload !== payload) attempt.current = { payload, key: randomUuid() };
    setSending(true);
    setReportNotice(null);
    try {
      await apiFetch(`/api/v1/destinations/${encodeURIComponent(id)}/feedback`, {
        method: "POST",
        headers: { "Idempotency-Key": attempt.current.key },
        body: JSON.parse(payload),
      });
      setReportNotice({ tone: "success", message: "Đã gửi báo cáo. Cảm ơn bạn đã giúp dữ liệu chính xác hơn." });
      setReporting(false);
      setNote("");
    } catch (err) {
      setReportNotice({ tone: "error", message: err instanceof ApiError ? err.message : "Chưa gửi được báo cáo." });
    } finally {
      setSending(false);
    }
  }

  if (loading) return <Loading label="Đang tải điểm đến..." />;

  if (!place) {
    return (
      <View style={styles.content}>
        <Notice tone="error">{error ?? "Không tìm thấy điểm đến."}</Notice>
        <Button label="Thử lại" variant="secondary" onPress={() => void load()} />
      </View>
    );
  }

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} keyboardVerticalOffset={90} style={styles.flex}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Stack.Screen options={{ title: place.canonical_name }} />
        <Text style={text.title}>{place.canonical_name}</Text>
        <Text style={text.muted}>{CATEGORY_LABELS[place.category] ?? "Điểm đến"}</Text>
        {place.description ? <Text style={text.body}>{place.description}</Text> : null}

        <Card>
          <Text style={text.strong}>Giờ mở cửa</Text>
          <Text style={text.body}>{formatOpeningHours(place.opening_hours_json)}</Text>
          <Text style={text.strong}>Giá vé tham khảo</Text>
          <Text style={text.body}>{formatTicketPrice(place.estimated_ticket_price_vnd)}</Text>
          {place.is_stale ? <Text style={text.muted}>Thông tin này lâu chưa được kiểm tra lại.</Text> : null}
        </Card>

        <MapPanel points={points} height={220} />
        <Directions place={points[0]} variant="secondary" />

        {addNotice ? <Notice tone={addNotice.tone}>{addNotice.message}</Notice> : null}
        {trips === null ? (
          <Button label="Thêm vào chuyến đi" icon="add-circle-outline" onPress={() => void chooseTrip()} />
        ) : trips.length === 0 ? (
          <Card>
            <Text style={text.body}>Bạn chưa có chuyến đi nào.</Text>
            <Button label="Tạo chuyến đi" onPress={() => router.push("/trip/new")} />
          </Card>
        ) : (
          <Card>
            <Text style={text.strong}>Chọn chuyến đi</Text>
            {trips.map((trip) => (
              <Button key={trip.id} label={trip.title} variant="secondary" loading={adding === trip.id} disabled={adding !== null} onPress={() => void addTo(trip)} />
            ))}
            <Button label="Huỷ" variant="ghost" onPress={() => setTrips(null)} />
          </Card>
        )}

        <SectionTitle>Thông tin chưa đúng?</SectionTitle>
        {reportNotice ? <Notice tone={reportNotice.tone}>{reportNotice.message}</Notice> : null}
        {reporting ? (
          <Card>
            <View style={styles.wrap}>
              {ISSUES.map((option) => (
                <Chip key={option.value} label={option.label} selected={issue === option.value} onPress={() => setIssue(option.value)} />
              ))}
            </View>
            <Field
              label="Ghi chú (không bắt buộc)"
              value={note}
              onChangeText={setNote}
              multiline
              maxLength={500}
              hint="Đừng ghi số điện thoại hay thông tin cá nhân."
            />
            <Button label="Gửi báo cáo" loading={sending} onPress={() => void sendReport()} />
            <Button label="Huỷ" variant="ghost" onPress={() => setReporting(false)} />
          </Card>
        ) : (
          <Button
            label="Báo thông tin sai"
            icon="flag-outline"
            variant="secondary"
            onPress={() => (user ? setReporting(true) : router.push("/login"))}
          />
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: space.lg, gap: space.md, paddingBottom: space.xxl },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
});
