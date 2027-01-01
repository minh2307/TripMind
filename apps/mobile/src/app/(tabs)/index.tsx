import { Ionicons } from "@expo/vector-icons";
import * as Location from "expo-location";
import { useRouter } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FlatList, Pressable, RefreshControl, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";

import { MapPanel } from "@/components/map-panel";
import { Button, Chip, EmptyState, Loading, Notice, text } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { CATEGORY_CHIPS, CATEGORY_LABELS, formatTicketPrice } from "@/lib/format";
import { MIN_TOUCH, colors, radius, space } from "@/lib/theme";
import type { DestinationItem } from "@/lib/types";

const PAGE_SIZE = 20;
/** The API only serves places inside Vietnam's bounding box. */
const insideVietnam = (lat: number, lng: number) => lat >= 8 && lat <= 23.5 && lng >= 102 && lng <= 110;

export default function ExploreScreen() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");
  const [category, setCategory] = useState("");
  const [near, setNear] = useState<{ lat: number; lng: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [locationNote, setLocationNote] = useState<string | null>(null);
  const [showMap, setShowMap] = useState(false);

  const [items, setItems] = useState<DestinationItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);

  const load = useCallback(
    async (nextPage: number, mode: "replace" | "append" | "refresh") => {
      const id = ++requestId.current;
      if (mode === "replace") setLoading(true);
      if (mode === "append") setLoadingMore(true);
      if (mode === "refresh") setRefreshing(true);
      setError(null);
      try {
        const params = new URLSearchParams({ page: String(nextPage), page_size: String(PAGE_SIZE) });
        if (applied) params.set("q", applied);
        if (category) params.set("category", category);
        if (near) {
          // Two decimals is about 1 km: only an approximate position ever leaves the device.
          params.set("lat", near.lat.toFixed(2));
          params.set("lng", near.lng.toFixed(2));
          params.set("radius_km", "20");
        }
        const res = await apiFetch<{ items: DestinationItem[]; total: number }>(`/api/v1/destinations?${params}`);
        if (id !== requestId.current) return;
        const next = res.items ?? [];
        setItems((previous) => (mode === "append" ? [...previous, ...next] : next));
        setTotal(res.total ?? next.length);
        setPage(nextPage);
      } catch (err) {
        if (id !== requestId.current) return;
        setError(err instanceof ApiError ? err.message : "Không tải được danh sách điểm đến.");
      } finally {
        if (id === requestId.current) {
          setLoading(false);
          setLoadingMore(false);
          setRefreshing(false);
        }
      }
    },
    [applied, category, near],
  );

  useEffect(() => {
    void load(1, "replace");
  }, [load]);

  /** Location is asked for only when the traveler taps "Gần tôi", and read once. */
  async function toggleNearMe() {
    setLocationNote(null);
    if (near) {
      setNear(null);
      return;
    }
    setLocating(true);
    try {
      const permission = await Location.requestForegroundPermissionsAsync();
      if (!permission.granted) {
        setLocationNote("Bạn chưa cho phép dùng vị trí. Bạn vẫn có thể tìm theo tên hoặc loại địa điểm.");
        return;
      }
      const position = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
      const { latitude, longitude } = position.coords;
      if (!insideVietnam(latitude, longitude)) {
        setLocationNote("TripMind hiện chỉ có điểm đến tại Việt Nam, nên chưa gợi ý được quanh vị trí của bạn.");
        return;
      }
      setNear({ lat: latitude, lng: longitude });
    } catch {
      setLocationNote("Không xác định được vị trí lúc này. Vui lòng thử lại.");
    } finally {
      setLocating(false);
    }
  }

  const points = useMemo(
    () => items.map((item) => ({ id: item.destination_id, label: item.canonical_name, latitude: item.latitude, longitude: item.longitude })),
    [items],
  );
  const open = useCallback((id: string) => router.push({ pathname: "/destination/[id]", params: { id } }), [router]);
  const hasMore = items.length < total;

  return (
    <FlatList
      data={items}
      keyExtractor={(item) => item.destination_id}
      contentContainerStyle={styles.content}
      keyboardShouldPersistTaps="handled"
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void load(1, "refresh")} tintColor={colors.primary} />}
      onEndReachedThreshold={0.4}
      onEndReached={() => {
        if (hasMore && !loading && !loadingMore && !error) void load(page + 1, "append");
      }}
      ListHeaderComponent={
        <View style={styles.header}>
          <View style={styles.searchRow}>
            <Ionicons name="search" size={18} color={colors.textMuted} />
            <TextInput
              accessibilityLabel="Tìm điểm đến"
              placeholder="Tìm điểm đến, món ăn, thành phố..."
              placeholderTextColor="#94A3B8"
              value={query}
              onChangeText={setQuery}
              onSubmitEditing={() => setApplied(query.trim())}
              returnKeyType="search"
              maxLength={200}
              style={styles.searchInput}
            />
            {query ? (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Xoá từ khoá"
                hitSlop={12}
                onPress={() => {
                  setQuery("");
                  setApplied("");
                }}
              >
                <Ionicons name="close-circle" size={20} color={colors.textMuted} />
              </Pressable>
            ) : null}
          </View>

          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
            {CATEGORY_CHIPS.map((chip) => (
              <Chip key={chip.value || "all"} label={chip.label} selected={category === chip.value} onPress={() => setCategory(chip.value)} />
            ))}
          </ScrollView>

          <View style={styles.actions}>
            <Button
              label={near ? "Đang lọc quanh bạn" : "Gần tôi"}
              icon={near ? "checkmark-circle" : "navigate-outline"}
              variant={near ? "primary" : "secondary"}
              loading={locating}
              onPress={() => void toggleNearMe()}
              style={styles.action}
            />
            <Button
              label={showMap ? "Ẩn bản đồ" : "Xem bản đồ"}
              icon="map-outline"
              variant="secondary"
              onPress={() => setShowMap((value) => !value)}
              style={styles.action}
            />
          </View>

          {locationNote ? <Notice tone="warning">{locationNote}</Notice> : null}
          {showMap && points.length > 0 ? <MapPanel points={points} onSelect={open} height={260} /> : null}
          {error ? (
            <View style={styles.errorBox}>
              <Notice tone="error">{error}</Notice>
              <Button label="Thử lại" variant="secondary" onPress={() => void load(1, "replace")} />
            </View>
          ) : null}
          {!loading && !error ? <Text style={text.muted}>{total} điểm đến</Text> : null}
        </View>
      }
      renderItem={({ item }) => (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${item.canonical_name}, ${CATEGORY_LABELS[item.category] ?? "Điểm đến"}`}
          onPress={() => open(item.destination_id)}
          style={({ pressed }) => [styles.card, pressed && styles.pressed]}
        >
          <View style={styles.cardBody}>
            <Text style={text.strong} numberOfLines={2}>
              {item.canonical_name}
            </Text>
            <Text style={text.muted}>
              {CATEGORY_LABELS[item.category] ?? "Điểm đến"} · Vé: {formatTicketPrice(item.estimated_ticket_price_vnd)}
            </Text>
            {item.description ? (
              <Text style={text.muted} numberOfLines={2}>
                {item.description}
              </Text>
            ) : null}
          </View>
          <Ionicons name="chevron-forward" size={18} color={colors.textMuted} />
        </Pressable>
      )}
      ListEmptyComponent={
        loading ? (
          <Loading label="Đang tải điểm đến..." />
        ) : error ? undefined : (
          <EmptyState
            icon="search-outline"
            title="Chưa tìm thấy điểm đến phù hợp"
            body="Thử từ khoá khác, bỏ bớt bộ lọc, hoặc nêu rõ tỉnh, thành phố."
          />
        )
      }
      ListFooterComponent={loadingMore ? <Loading label="Đang tải thêm..." /> : undefined}
    />
  );
}

const styles = StyleSheet.create({
  content: { padding: space.lg, gap: space.md },
  header: { gap: space.md },
  searchRow: {
    minHeight: MIN_TOUCH,
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    paddingHorizontal: space.md,
    borderRadius: radius.pill,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  searchInput: { flex: 1, fontSize: 16, color: colors.text, minHeight: MIN_TOUCH },
  chips: { gap: space.sm, paddingRight: space.lg },
  actions: { flexDirection: "row", gap: space.sm },
  action: { flex: 1 },
  errorBox: { gap: space.sm },
  card: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  cardBody: { flex: 1, gap: space.xs },
  pressed: { opacity: 0.75 },
});
