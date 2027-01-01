import { Stack, useLocalSearchParams } from "expo-router";
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";

import { DayRoute, Directions } from "@/components/directions";
import { MapPanel } from "@/components/map-panel";
import { Button, Card, EmptyState, Loading, Notice, SectionTitle, text } from "@/components/ui";
import { WeatherStrip } from "@/components/weather-strip";
import { ApiError, apiFetch } from "@/lib/api";
import { CATEGORY_LABELS, formatDate, formatDuration, formatTransportMode } from "@/lib/format";
import { space } from "@/lib/theme";
import type { DailyWeatherResponse, SharedTripPayload } from "@/lib/types";

interface SharedStop {
  key: string;
  name: string;
  category?: string;
  latitude?: number;
  longitude?: number;
  day?: number;
  detail: string;
}

/** A traveler's share link and a guide's live itinerary arrive in two shapes; the screen shows one list. */
function stopsOf(data: SharedTripPayload): SharedStop[] {
  const planned = data.itinerary?.stops;
  if (planned?.length) {
    return planned.map((stop, index) => ({
      key: `${stop.destination_id}-${index}`,
      name: stop.canonical_name,
      category: stop.category,
      latitude: stop.latitude,
      longitude: stop.longitude,
      day: stop.day_number,
      detail: [stop.planned_time, formatDuration(stop.duration_minutes)].filter(Boolean).join(" · "),
    }));
  }
  return (data.active_stops_json ?? []).map((stop, index) => ({
    key: `${stop.destination_id}-${index}`,
    name: stop.canonical_name,
    category: stop.category,
    latitude: stop.latitude,
    longitude: stop.longitude,
    detail: [stop.time_slot, stop.note].filter(Boolean).join(" · "),
  }));
}

export default function SharedTripScreen() {
  const { token } = useLocalSearchParams<{ token: string }>();
  const [data, setData] = useState<SharedTripPayload | null>(null);
  const [weather, setWeather] = useState<DailyWeatherResponse | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "gone" | "error">("loading");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setState("loading");
    const path = encodeURIComponent(token);
    // The link itself is the permission, so it is opened without the viewer's session.
    const open = { token: null } as const;
    try {
      const res = await apiFetch<SharedTripPayload>(`/api/v1/demo/shared-trips/${path}`, open).catch((err: unknown) => {
        if (!(err instanceof ApiError && err.status === 404)) throw err;
        return apiFetch<SharedTripPayload>(`/api/v1/guide/live-shared/${path}`, open);
      });
      setData(res);
      setState("ready");
      apiFetch<DailyWeatherResponse>(`/api/v1/shared/${path}/weather`, open).then(setWeather).catch(() => {});
    } catch (err) {
      if (err instanceof ApiError && (err.status === 404 || err.status === 410)) {
        setState("gone");
      } else {
        setError(err instanceof ApiError ? err.message : "Không mở được chuyến đi.");
        setState("error");
      }
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  const stops = useMemo(() => (data ? stopsOf(data) : []), [data]);
  const points = useMemo(
    () =>
      stops
        .filter((stop) => typeof stop.latitude === "number" && typeof stop.longitude === "number")
        .map((stop, index) => ({ id: stop.key, label: stop.name, latitude: stop.latitude as number, longitude: stop.longitude as number, order: index + 1, day: stop.day })),
    [stops],
  );

  if (state === "loading") return <Loading label="Đang mở chuyến đi..." />;
  if (state === "gone") {
    return <EmptyState icon="link-outline" title="Liên kết không còn hiệu lực" body="Liên kết chia sẻ đã hết hạn hoặc bị thu hồi. Hãy xin người gửi một liên kết mới." />;
  }
  if (state === "error" || !data) {
    return (
      <View style={styles.content}>
        <Notice tone="error">{error ?? "Không mở được chuyến đi."}</Notice>
        <Button label="Thử lại" variant="secondary" onPress={() => void load()} />
      </View>
    );
  }

  const expires = data.share_expires_at ?? data.expires_at;

  return (
    <ScrollView contentContainerStyle={styles.content}>
      <Stack.Screen options={{ title: data.title }} />
      <Card>
        <Text style={text.title}>{data.title}</Text>
        {data.start_date && data.end_date ? (
          <Text style={text.muted}>
            {formatDate(data.start_date)} – {formatDate(data.end_date)}
            {data.transport_mode ? ` · ${formatTransportMode(data.transport_mode)}` : ""}
          </Text>
        ) : null}
        <Text style={text.muted}>Chỉ xem{expires ? ` · Liên kết hết hạn ${formatDate(expires)}` : ""}</Text>
      </Card>

      {data.meeting_time_text || data.pickup_pin_label ? (
        <Card>
          <Text style={text.strong}>Điểm hẹn</Text>
          {data.meeting_time_text ? <Text style={text.body}>{data.meeting_time_text}</Text> : null}
          {data.pickup_pin_label ? <Text style={text.body}>{data.pickup_pin_label}</Text> : null}
          {data.pickup_pin_lat != null && data.pickup_pin_lng != null ? (
            <Directions place={{ label: data.pickup_pin_label || "điểm hẹn", latitude: data.pickup_pin_lat, longitude: data.pickup_pin_lng }} />
          ) : null}
        </Card>
      ) : null}

      <WeatherStrip weather={weather} />
      {points.length > 0 ? <MapPanel points={points} connect height={240} /> : null}

      <SectionTitle>Lịch trình</SectionTitle>
      {stops.length === 0 ? <Text style={text.muted}>Chuyến đi này chưa có điểm dừng.</Text> : null}
      {stops.map((stop, index) => (
        <Fragment key={stop.key}>
        {index === 0 || stop.day !== stops[index - 1].day ? <DayRoute places={points.filter((point) => point.day === stop.day)} /> : null}
        <Card>
          {stop.day ? <Text style={text.muted}>Ngày {stop.day}</Text> : null}
          <Text style={text.strong}>
            {index + 1}. {stop.name}
          </Text>
          <Text style={text.muted}>{[stop.category ? CATEGORY_LABELS[stop.category] : null, stop.detail].filter(Boolean).join(" · ")}</Text>
          {typeof stop.latitude === "number" && typeof stop.longitude === "number" ? (
            <Directions place={{ label: stop.name, latitude: stop.latitude, longitude: stop.longitude }} />
          ) : null}
        </Card>
        </Fragment>
      ))}

      {data.checklist_json?.length ? (
        <Card>
          <Text style={text.strong}>Cần chuẩn bị</Text>
          {data.checklist_json.map((item) => (
            <Text key={item.label} style={text.body}>
              {item.done ? "✓" : "○"} {item.label}
            </Text>
          ))}
        </Card>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { padding: space.lg, gap: space.md, paddingBottom: space.xxl },
});
