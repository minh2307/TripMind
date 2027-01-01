import { Ionicons } from "@expo/vector-icons";
import * as Clipboard from "expo-clipboard";
import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Platform, Pressable, ScrollView, Share, StyleSheet, Text, View } from "react-native";

import { DayRoute, Directions } from "@/components/directions";
import { MapPanel } from "@/components/map-panel";
import { Button, Card, Chip, EmptyState, Field, Loading, Notice, SectionTitle, text } from "@/components/ui";
import { WeatherStrip } from "@/components/weather-strip";
import { ApiError, apiFetch } from "@/lib/api";
import { WEB_BASE_URL } from "@/lib/config";
import { confirmDestructive } from "@/lib/confirm";
import { CATEGORY_LABELS, formatDate, formatDistance, formatDuration, formatTransportMode } from "@/lib/format";
import { loadOfflineTrip, removeOfflineTrip, saveOfflineTrip } from "@/lib/storage";
import { MIN_TOUCH, colors, radius, space } from "@/lib/theme";
import type { DailyWeatherResponse, DestinationItem, TripDetail, TripRoute, TripStop } from "@/lib/types";

interface OfflineTrip {
  trip: TripDetail;
  weather: DailyWeatherResponse | null;
}

/** Stops stay sorted by day; the position inside the array is the order inside the day. */
function byDay(stops: TripStop[]): TripStop[] {
  return stops.map((stop, index) => ({ stop, index })).sort((a, b) => a.stop.day_number - b.stop.day_number || a.index - b.index).map((entry) => entry.stop);
}

export default function TripDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();

  const [trip, setTrip] = useState<TripDetail | null>(null);
  const [stops, setStops] = useState<TripStop[]>([]);
  const [weather, setWeather] = useState<DailyWeatherResponse | null>(null);
  const [offlineSavedAt, setOfflineSavedAt] = useState<string | null>(null);
  const [viewingOffline, setViewingOffline] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [results, setResults] = useState<DestinationItem[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [addDay, setAddDay] = useState(1);

  const dirty = Boolean(trip && stops !== trip.stops);

  const loadWeather = useCallback(async () => {
    try {
      setWeather(await apiFetch<DailyWeatherResponse>(`/api/v1/trips/${id}/weather`));
    } catch {
      // The forecast is an extra; the itinerary stays usable without it.
    }
  }, [id]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const copy = await loadOfflineTrip<OfflineTrip>(id);
    setOfflineSavedAt(copy?.savedAt ?? null);
    try {
      const data = await apiFetch<TripDetail>(`/api/v1/trips/${id}`);
      setTrip(data);
      setStops(data.stops ?? []);
      setViewingOffline(false);
      void loadWeather();
    } catch (err) {
      const offline = err instanceof ApiError && err.status === 0;
      if (offline && copy) {
        setTrip(copy.data.trip);
        setStops(copy.data.trip.stops ?? []);
        setWeather(copy.data.weather);
        setViewingOffline(true);
      } else {
        setError(err instanceof ApiError ? err.message : "Không tải được chuyến đi.");
      }
    } finally {
      setLoading(false);
    }
  }, [id, loadWeather]);

  useEffect(() => {
    void load();
  }, [load]);

  const dayCount = useMemo(() => {
    if (!trip) return 1;
    const span = Math.round((Date.parse(trip.end_date) - Date.parse(trip.start_date)) / 86_400_000) + 1;
    return Math.min(30, Math.max(1, span || 1, ...stops.map((stop) => stop.day_number || 1)));
  }, [trip, stops]);

  const points = useMemo(
    () => stops.map((stop, index) => ({ id: `${index}`, label: stop.canonical_name, latitude: stop.latitude, longitude: stop.longitude, order: index + 1, day: stop.day_number })),
    [stops],
  );

  function applyRoute(route: TripRoute) {
    setStops(route.stops);
    setTrip((previous) => previous && { ...previous, ...route });
  }

  function move(index: number, direction: -1 | 1) {
    const next = [...stops];
    const stop = next[index];
    const neighbour = next[index + direction];
    if (neighbour && neighbour.day_number === stop.day_number) {
      next[index] = neighbour;
      next[index + direction] = stop;
    } else {
      // At the edge of a day the stop crosses into the day before or after.
      const day = stop.day_number + direction;
      if (day < 1 || day > dayCount) return;
      next[index] = { ...stop, day_number: day };
    }
    setStops(byDay(next));
    setNotice(null);
  }

  async function save() {
    if (!trip || saving) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const route = await apiFetch<TripRoute>(`/api/v1/trips/${id}/stops`, {
        method: "PUT",
        timeoutMs: 45_000,
        body: {
          stops: stops.map((stop, index) => ({
            destination_id: stop.destination_id,
            day_number: stop.day_number || 1,
            stop_order: index + 1,
            planned_time: stop.planned_time?.trim() || null,
            duration_minutes: stop.duration_minutes || 60,
            note: stop.note?.trim() || null,
          })),
        },
      });
      applyRoute(route);
      setNotice("Đã lưu lịch trình.");
      void loadWeather();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không lưu được lịch trình.");
    } finally {
      setSaving(false);
    }
  }

  async function swapForNearby(stop: TripStop) {
    if (saving || dirty) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const route = await apiFetch<TripRoute & { swapped: boolean }>(`/api/v1/trips/${id}/plan-b`, {
        method: "POST",
        timeoutMs: 45_000,
        body: { destination_id: stop.destination_id, radius_km: 50, apply_swap: true },
      });
      if (route.swapped && route.stops) {
        applyRoute(route);
        setNotice("Đã đổi sang điểm đến thay thế gần nhất.");
        void loadWeather();
      } else {
        setNotice("Chưa có điểm thay thế phù hợp quanh đây.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không tìm được điểm thay thế.");
    } finally {
      setSaving(false);
    }
  }

  async function searchPlaces() {
    const keyword = search.trim();
    if (keyword.length < 2) return;
    setSearching(true);
    try {
      const params = new URLSearchParams({ q: keyword, page_size: "8" });
      setResults((await apiFetch<{ items: DestinationItem[] }>(`/api/v1/destinations?${params}`)).items ?? []);
    } catch {
      setResults([]);
    } finally {
      setSearching(false);
    }
  }

  function addStop(place: DestinationItem) {
    const day = Math.min(addDay, dayCount);
    const stop: TripStop = {
      destination_id: place.destination_id,
      canonical_name: place.canonical_name,
      category: place.category,
      latitude: place.latitude,
      longitude: place.longitude,
      province_code: place.province_code,
      estimated_ticket_price_vnd: place.estimated_ticket_price_vnd,
      verification_status: place.verification_status,
      data_quality_score: place.data_quality_score,
      day_number: day,
      stop_order: stops.length + 1,
      duration_minutes: 60,
    };
    setStops(byDay([...stops, stop]));
    setResults(null);
    setSearch("");
    setNotice(null);
  }

  async function share() {
    setError(null);
    try {
      const res = await apiFetch<{ share_url: string }>(`/api/v1/trips/${id}/share`, { method: "POST", body: { expires_in_hours: 168 } });
      const url = `${WEB_BASE_URL}${res.share_url}`;
      if (Platform.OS === "web") {
        await Clipboard.setStringAsync(url);
        setNotice("Đã sao chép liên kết chia sẻ. Liên kết có hiệu lực 7 ngày.");
      } else {
        await Share.share({ message: `${trip?.title ?? "Chuyến đi"}: ${url}` });
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không tạo được liên kết chia sẻ.");
    }
  }

  async function toggleOffline() {
    if (!trip) return;
    if (offlineSavedAt) {
      await removeOfflineTrip(id);
      setOfflineSavedAt(null);
      setNotice("Đã xoá bản lưu ngoại tuyến.");
    } else {
      try {
        await saveOfflineTrip<OfflineTrip>(id, { trip: { ...trip, stops }, weather });
        setOfflineSavedAt(new Date().toISOString());
        setNotice("Đã lưu để xem khi không có mạng.");
      } catch {
        setError("Không lưu được vào thiết bị. Bộ nhớ có thể đã đầy.");
      }
    }
  }

  async function remove() {
    if (!(await confirmDestructive("Xoá chuyến đi?", `“${trip?.title ?? ""}” sẽ bị xoá vĩnh viễn.`, "Xoá"))) return;
    try {
      await apiFetch(`/api/v1/trips/${id}`, { method: "DELETE" });
      await removeOfflineTrip(id);
      router.back();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không xoá được chuyến đi.");
    }
  }

  if (loading) return <Loading label="Đang tải chuyến đi..." />;

  if (!trip) {
    return (
      <View style={styles.content}>
        <Notice tone="error">{error ?? "Không tìm thấy chuyến đi."}</Notice>
        <Button label="Thử lại" variant="secondary" onPress={() => void load()} />
      </View>
    );
  }

  const route = !dirty && trip.routing_status !== "ROUTING_UNAVAILABLE" ? trip : null;

  return (
    <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
      <Stack.Screen options={{ title: trip.title }} />

      {viewingOffline ? (
        <Notice tone="warning">
          Không có mạng. Bạn đang xem bản lưu ngoại tuyến{offlineSavedAt ? ` từ ${formatDate(offlineSavedAt)}` : ""}; chưa chỉnh sửa được.
        </Notice>
      ) : null}
      {error ? <Notice tone="error">{error}</Notice> : null}
      {notice ? <Notice tone="success">{notice}</Notice> : null}

      <Card>
        <Text style={text.title}>{trip.title}</Text>
        <Text style={text.muted}>
          {formatDate(trip.start_date)} – {formatDate(trip.end_date)} · {formatTransportMode(trip.transport_mode)}
        </Text>
        {route && stops.length > 1 ? (
          <Text style={text.muted}>
            Quãng đường {formatDistance(route.total_distance_km)} · Di chuyển khoảng {formatDuration(route.total_duration_minutes)}
          </Text>
        ) : null}
      </Card>

      {viewingOffline ? null : (
        <View style={styles.actions}>
          <Button label="Chia sẻ" icon="share-outline" variant="secondary" onPress={() => void share()} style={styles.action} />
          <Button
            label={offlineSavedAt ? "Bỏ lưu" : "Lưu ngoại tuyến"}
            icon={offlineSavedAt ? "cloud-done-outline" : "cloud-download-outline"}
            variant="secondary"
            onPress={() => void toggleOffline()}
            style={styles.action}
          />
        </View>
      )}

      <WeatherStrip weather={weather} />
      {points.length > 0 ? <MapPanel points={points} connect height={240} /> : null}

      <SectionTitle>Lịch trình</SectionTitle>
      {stops.length === 0 ? (
        <EmptyState icon="flag-outline" title="Chưa có điểm dừng" body="Tìm và thêm điểm đến ở bên dưới." />
      ) : (
        Array.from({ length: dayCount }, (_, dayIndex) => dayIndex + 1).map((day) => {
          const dayStops = stops.map((stop, index) => ({ stop, index })).filter((entry) => entry.stop.day_number === day);
          if (dayStops.length === 0) return null;
          return (
            <View key={day} style={styles.day}>
              <Text style={text.strong}>Ngày {day}</Text>
              <DayRoute places={dayStops.map(({ index }) => points[index])} />
              {dayStops.map(({ stop, index }) => (
                <View key={`${stop.destination_id}-${index}`} style={styles.stop}>
                  <View style={styles.stopHead}>
                    <View style={styles.badge}>
                      <Text style={styles.badgeText}>{index + 1}</Text>
                    </View>
                    <Pressable
                      accessibilityRole="button"
                      accessibilityLabel={`Xem ${stop.canonical_name}`}
                      style={styles.stopBody}
                      onPress={() => router.push({ pathname: "/destination/[id]", params: { id: stop.destination_id } })}
                    >
                      <Text style={text.strong}>{stop.canonical_name}</Text>
                      <Text style={text.muted}>
                        {CATEGORY_LABELS[stop.category] ?? "Điểm đến"}
                        {stop.planned_time ? ` · ${stop.planned_time}` : ""} · {formatDuration(stop.duration_minutes)}
                      </Text>
                      {stop.note ? <Text style={text.muted}>{stop.note}</Text> : null}
                    </Pressable>
                  </View>
                  <Directions place={points[index]} />
                  {viewingOffline ? null : (
                    <View style={styles.stopTools}>
                      <IconButton icon="arrow-up" label={`Đưa ${stop.canonical_name} lên trước`} disabled={index === 0 && day === 1} onPress={() => move(index, -1)} />
                      <IconButton
                        icon="arrow-down"
                        label={`Đưa ${stop.canonical_name} xuống sau`}
                        disabled={index === stops.length - 1 && day === dayCount}
                        onPress={() => move(index, 1)}
                      />
                      <IconButton
                        icon="swap-horizontal"
                        label={`Đổi ${stop.canonical_name} sang điểm gần đó`}
                        disabled={dirty || saving}
                        onPress={() => void swapForNearby(stop)}
                      />
                      <IconButton
                        icon="trash-outline"
                        label={`Bỏ ${stop.canonical_name} khỏi lịch trình`}
                        danger
                        onPress={() => setStops(stops.filter((_, position) => position !== index))}
                      />
                    </View>
                  )}
                </View>
              ))}
            </View>
          );
        })
      )}

      {dirty ? (
        <View style={styles.actions}>
          <Button label="Lưu thay đổi" icon="save-outline" loading={saving} onPress={() => void save()} style={styles.action} />
          <Button label="Hoàn tác" variant="secondary" disabled={saving} onPress={() => setStops(trip.stops)} style={styles.action} />
        </View>
      ) : null}

      {viewingOffline ? null : (
        <>
          <SectionTitle>Thêm điểm dừng</SectionTitle>
          <Card>
            <Field
              label="Tìm điểm đến"
              placeholder="Tên địa điểm hoặc thành phố"
              value={search}
              onChangeText={setSearch}
              onSubmitEditing={() => void searchPlaces()}
              returnKeyType="search"
              maxLength={200}
            />
            {dayCount > 1 ? (
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
                {Array.from({ length: dayCount }, (_, dayIndex) => dayIndex + 1).map((day) => (
                  <Chip key={day} label={`Ngày ${day}`} selected={Math.min(addDay, dayCount) === day} onPress={() => setAddDay(day)} />
                ))}
              </ScrollView>
            ) : null}
            <Button label="Tìm" icon="search" variant="secondary" loading={searching} disabled={search.trim().length < 2} onPress={() => void searchPlaces()} />
            {results?.length === 0 ? <Text style={text.muted}>Không tìm thấy điểm đến phù hợp.</Text> : null}
            {results?.map((place) => (
              <Pressable
                key={place.destination_id}
                accessibilityRole="button"
                accessibilityLabel={`Thêm ${place.canonical_name} vào ngày ${Math.min(addDay, dayCount)}`}
                onPress={() => addStop(place)}
                style={({ pressed }) => [styles.result, pressed && styles.pressed]}
              >
                <View style={styles.stopBody}>
                  <Text style={text.strong}>{place.canonical_name}</Text>
                  <Text style={text.muted}>{CATEGORY_LABELS[place.category] ?? "Điểm đến"}</Text>
                </View>
                <Ionicons name="add-circle-outline" size={22} color={colors.primary} />
              </Pressable>
            ))}
          </Card>
          <Button label="Xoá chuyến đi" icon="trash-outline" variant="ghost" onPress={() => void remove()} />
        </>
      )}
    </ScrollView>
  );
}

function IconButton({ icon, label, onPress, disabled, danger }: { icon: "arrow-up" | "arrow-down" | "swap-horizontal" | "trash-outline"; label: string; onPress: () => void; disabled?: boolean; danger?: boolean }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: Boolean(disabled) }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [styles.iconButton, pressed && styles.pressed, disabled && styles.disabled]}
    >
      <Ionicons name={icon} size={20} color={danger ? colors.danger : colors.primary} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  content: { padding: space.lg, gap: space.md, paddingBottom: space.xxl },
  actions: { flexDirection: "row", gap: space.sm },
  action: { flex: 1 },
  day: { gap: space.sm },
  stop: { gap: space.sm, padding: space.md, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  stopHead: { flexDirection: "row", gap: space.md, alignItems: "flex-start" },
  stopBody: { flex: 1, gap: 2 },
  badge: { width: 28, height: 28, borderRadius: 14, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
  badgeText: { color: "#FFFFFF", fontSize: 13, fontWeight: "700" },
  stopTools: { flexDirection: "row", justifyContent: "flex-end", gap: space.sm },
  iconButton: {
    width: MIN_TOUCH,
    height: MIN_TOUCH,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.surface,
  },
  chips: { gap: space.sm },
  result: { minHeight: MIN_TOUCH, flexDirection: "row", alignItems: "center", gap: space.md, paddingVertical: space.sm },
  pressed: { opacity: 0.7 },
  disabled: { opacity: 0.35 },
});
