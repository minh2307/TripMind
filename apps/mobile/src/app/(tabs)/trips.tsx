import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import { FlatList, Pressable, RefreshControl, StyleSheet, Text, View } from "react-native";

import { Button, EmptyState, Loading, Notice, text } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, formatTransportMode } from "@/lib/format";
import { colors, radius, space } from "@/lib/theme";
import type { TripRow } from "@/lib/types";

export default function TripsScreen() {
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();
  const [trips, setTrips] = useState<TripRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setTrips((await apiFetch<{ items: TripRow[] }>("/api/v1/trips")).items ?? []);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không tải được danh sách chuyến đi.");
    } finally {
      setRefreshing(false);
    }
  }, []);

  // Reload whenever the tab comes back into view: a trip may have been created, edited or deleted.
  useFocusEffect(
    useCallback(() => {
      if (user) void load();
      else setTrips(null);
    }, [user, load]),
  );

  if (authLoading) return <Loading />;

  if (!user) {
    return (
      <EmptyState
        icon="map-outline"
        title="Lưu chuyến đi của bạn"
        body="Đăng nhập để tạo lịch trình, sắp xếp điểm dừng, xem thời tiết và chia sẻ với bạn đồng hành."
        action={<Button label="Đăng nhập" onPress={() => router.push("/login")} />}
      />
    );
  }

  return (
    <FlatList
      data={trips ?? []}
      keyExtractor={(trip) => trip.id}
      contentContainerStyle={styles.content}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          tintColor={colors.primary}
          onRefresh={() => {
            setRefreshing(true);
            void load();
          }}
        />
      }
      ListHeaderComponent={
        <View style={styles.header}>
          <Button label="Tạo chuyến đi" icon="add" onPress={() => router.push("/trip/new")} />
          <Button label="Lập lịch trình bằng AI" icon="sparkles-outline" variant="secondary" onPress={() => router.push("/planner")} />
          {error ? <Notice tone="error">{error}</Notice> : null}
        </View>
      }
      renderItem={({ item }) => (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${item.title}, ${formatDate(item.start_date)} đến ${formatDate(item.end_date)}, ${item.stop_count} điểm dừng`}
          onPress={() => router.push({ pathname: "/trip/[id]", params: { id: item.id } })}
          style={({ pressed }) => [styles.card, pressed && styles.pressed]}
        >
          <View style={styles.cardBody}>
            <Text style={text.strong} numberOfLines={2}>
              {item.title}
            </Text>
            <Text style={text.muted}>
              {formatDate(item.start_date)} – {formatDate(item.end_date)}
            </Text>
            <Text style={text.muted}>
              {formatTransportMode(item.transport_mode)} · {item.stop_count} điểm dừng
              {item.active_share_count > 0 ? " · Đang chia sẻ" : ""}
            </Text>
          </View>
          <Ionicons name="chevron-forward" size={18} color={colors.textMuted} />
        </Pressable>
      )}
      ListEmptyComponent={
        trips === null && !error ? (
          <Loading label="Đang tải chuyến đi..." />
        ) : error ? undefined : (
          <EmptyState icon="airplane-outline" title="Chưa có chuyến đi nào" body="Tạo chuyến đi đầu tiên hoặc để AI gợi ý lịch trình cho bạn." />
        )
      }
    />
  );
}

const styles = StyleSheet.create({
  content: { padding: space.lg, gap: space.md },
  header: { gap: space.sm },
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
